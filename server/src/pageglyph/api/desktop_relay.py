"""Desktop WebSocket relay hub (ImageTrans desktop bridge).

Implements the public B4J wire protocol described in
``docs/research/2026-12-imagetrans-compat.md`` section 5: desktop clients
connect to ``/imagetrans``, announce ``set_name_and_password``, and receive
``Translate`` / ``TranslateRegion`` jobs as ``runFunction`` frames. Results
come back as ``set_translated`` events.

PageGlyph can translate locally itself, so this hub is an accelerator: the
HTTP handlers dispatch to a registered desktop instance first and fall back
to the local pipeline when there is no suitable instance or the desktop does
not answer in time. No GPL code is used; the protocol is implemented from
the wire format only.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import secrets
import time
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger(__name__)


@dataclass
class DesktopInstance:
    """One connected desktop client. ``websocket`` is duck-typed (send_text/close)."""

    id: str
    websocket: Any
    display_name: str = ""
    password: str = ""
    running: bool = False
    busy: bool = False
    current_request_key: str = ""
    pending: asyncio.Future[dict[str, Any] | None] | None = None


@dataclass(frozen=True)
class Reservation:
    """A busy-marked instance plus the future its result will arrive on."""

    instance: DesktopInstance
    future: asyncio.Future[dict[str, Any] | None] = field(compare=False)


class DesktopRelayHub:
    """Tracks desktop connections and routes translation jobs to them."""

    def __init__(self) -> None:
        self._instances: dict[str, DesktopInstance] = {}

    # -- connection lifecycle -------------------------------------------------

    def connect(self, websocket: Any) -> DesktopInstance:
        base = str(int(time.time() * 1000))
        instance_id = base
        suffix = 1
        while instance_id in self._instances:
            suffix += 1
            instance_id = f"{base}-{suffix}"
        instance = DesktopInstance(id=instance_id, websocket=websocket)
        self._instances[instance_id] = instance
        return instance

    def disconnect(self, instance: DesktopInstance) -> None:
        if self._instances.get(instance.id) is not instance:
            return
        del self._instances[instance.id]
        self._resolve_pending(instance, None)

    async def register(self, instance: DesktopInstance, name: str, password: str) -> None:
        """Set identity, closing any older connection with the same displayName."""
        if name:
            for other in list(self._instances.values()):
                if other is instance or other.display_name != name:
                    continue
                self._instances.pop(other.id, None)
                self._resolve_pending(other, None)
                with contextlib.suppress(Exception):
                    await other.websocket.close(code=1000)
        instance.display_name = name
        instance.password = password

    def set_running(self, instance: DesktopInstance, running: bool) -> None:
        instance.running = running

    def list_entries(self) -> list[dict[str, Any]]:
        return [
            {
                "name": instance.id,
                "displayName": instance.display_name,
                "running": instance.running,
            }
            for instance in self._instances.values()
            if instance.display_name
        ]

    # -- dispatch --------------------------------------------------------------

    def reserve(self, display_name: str, password: str) -> Reservation | None:
        """Synchronously pick an idle instance and mark it busy (no await between
        selection and reservation, so concurrent requests cannot double-book)."""
        registered = [i for i in self._instances.values() if i.display_name]

        def eligible(instance: DesktopInstance) -> bool:
            if instance.busy or instance.pending is not None:
                return False
            if not instance.password:
                return True
            return secrets.compare_digest(password, instance.password)

        exact = next((i for i in registered if i.display_name == display_name), None)
        chosen: DesktopInstance | None = None
        if exact is not None and eligible(exact):
            chosen = exact
        elif not password and (exact is not None or display_name in {"", "default"}):
            # Busy exact target (or an empty/``default`` target with no exact
            # match) with no password supplied: any idle instance may serve.
            chosen = next((i for i in registered if eligible(i)), None)
        if chosen is None:
            return None
        future: asyncio.Future[dict[str, Any] | None] = asyncio.get_running_loop().create_future()
        chosen.busy = True
        chosen.pending = future
        chosen.current_request_key = display_name or "default"
        return Reservation(instance=chosen, future=future)

    async def dispatch(
        self,
        reservation: Reservation,
        function: str,
        args: list[str],
        *,
        timeout: float,
    ) -> dict[str, Any] | None:
        """Send a ``runFunction`` frame and await ``set_translated``.

        Returns the result params, or ``None`` when the instance is
        unreachable or does not answer within ``timeout`` (callers then fall
        back to the local pipeline).
        """
        instance = reservation.instance
        try:
            await instance.websocket.send_text(
                json.dumps(
                    {"etype": "runFunction", "prop": function, "value": list(args)},
                    ensure_ascii=False,
                )
            )
        except Exception:
            log.warning("desktop relay send failed for function %s", function)
            self._resolve_pending(instance, None)
            return None
        try:
            return await asyncio.wait_for(
                asyncio.shield(reservation.future), timeout=max(0.1, timeout)
            )
        except TimeoutError:
            log.warning("desktop relay timeout for function %s", function)
            return None
        finally:
            if instance.pending is reservation.future:
                instance.pending = None
            instance.busy = False
            instance.current_request_key = ""

    def complete(self, instance: DesktopInstance, params: dict[str, Any]) -> bool:
        """Resolve the pending request for ``instance`` (``set_translated``)."""
        future = instance.pending
        if future is None or future.done():
            return False
        future.set_result(dict(params))
        return True

    def _resolve_pending(self, instance: DesktopInstance, result: dict[str, Any] | None) -> None:
        future = instance.pending
        instance.pending = None
        instance.busy = False
        instance.current_request_key = ""
        if future is not None and not future.done():
            future.set_result(result)
