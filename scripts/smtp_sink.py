from __future__ import annotations

import asyncio
import json
import os
import signal
from datetime import datetime, timezone
from email.parser import BytesParser
from pathlib import Path

from aiosmtpd.controller import Controller


class EvidenceHandler:
    async def handle_DATA(self, server, session, envelope):
        evidence = Path(os.getenv("EVIDENCE_DIR", "./evidence")) / "mailbox"
        evidence.mkdir(parents=True, exist_ok=True)
        parsed = BytesParser().parsebytes(envelope.original_content)
        message_id = parsed.get("Message-ID", "unknown")
        safe_id = message_id.strip("<>").replace("/", "_").replace("\\", "_")
        (evidence / f"{safe_id}.eml").write_bytes(envelope.original_content)
        record = {
            "message_id": message_id,
            "from": envelope.mail_from,
            "to": envelope.rcpt_tos,
            "subject": parsed.get("Subject"),
            "received_at": datetime.now(timezone.utc).isoformat(),
            "file": f"{safe_id}.eml",
        }
        (evidence / f"{safe_id}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(record, ensure_ascii=False), flush=True)
        return "250 Message accepted for delivery"


def main() -> None:
    host = os.getenv("SMTP_SINK_HOST", "127.0.0.1")
    port = int(os.getenv("SMTP_SINK_PORT", "25025"))
    controller = Controller(EvidenceHandler(), hostname=host, port=port)
    controller.start()
    print(f"egor_davydov SMTP evidence sink: {host}:{port}", flush=True)
    stopped = asyncio.Event()
    loop = asyncio.new_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stopped.set)
    try:
        loop.run_until_complete(stopped.wait())
    finally:
        controller.stop()
        loop.close()


if __name__ == "__main__":
    main()
