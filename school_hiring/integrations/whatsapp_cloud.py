"""Official WhatsApp Cloud API template-message adapter."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from . import NotificationDeliveryError

if TYPE_CHECKING:
    from ..models import Notification


class WhatsAppCloudAdapter:
    def __init__(self, config: Mapping[str, Any]):
        self.config = config

    def required(self, key: str) -> str:
        value = str(self.config.get(key, "")).strip()
        if not value:
            raise NotificationDeliveryError(f"{key} is not configured")
        return value

    def send(self, notification: Notification) -> str:
        api_url = self.required("WHATSAPP_API_URL")
        access_token = self.required("WHATSAPP_ACCESS_TOKEN")
        template_name = self.required("WHATSAPP_TEMPLATE_NAME")
        language = str(self.config.get("WHATSAPP_TEMPLATE_LANGUAGE", "en_US"))
        timeout = int(self.config.get("WHATSAPP_TIMEOUT", 15))
        parameters = notification.payload.get("template_parameters")
        if not isinstance(parameters, list) or not parameters:
            raise NotificationDeliveryError("WhatsApp template parameters are missing")

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": notification.recipient,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language},
                "components": [
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": str(value)} for value in parameters
                        ],
                    }
                ],
            },
        }
        request = Request(
            api_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urlopen(request, timeout=timeout) as response:
                if not 200 <= response.status < 300:
                    raise NotificationDeliveryError(
                        f"WhatsApp delivery failed with HTTP {response.status}"
                    )
                response_data = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            # Do not include response bodies or headers, which may contain private data.
            raise NotificationDeliveryError(
                f"WhatsApp delivery failed with HTTP {exc.code}"
            ) from exc
        except (URLError, OSError, ValueError) as exc:
            raise NotificationDeliveryError(f"WhatsApp delivery failed: {exc}") from exc

        try:
            return response_data["messages"][0]["id"]
        except (KeyError, IndexError, TypeError) as exc:
            raise NotificationDeliveryError(
                "WhatsApp provider response did not include a message ID"
            ) from exc
