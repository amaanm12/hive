import os
import uuid
import base64
import requests
from typing import Optional, Dict, Union

class MastercardPaymentTool:
    """
    Mastercard Payment Gateway Services (MPGS) Toolset.
    """

    def __init__(self):
        self.merchant_id = os.getenv("MASTERCARD_MERCHANT_ID")
        self.api_password = os.getenv("MASTERCARD_API_PASSWORD")
        #NA default
        self.base_url = os.getenv("MASTERCARD_BASE_URL", "https://na-gateway.mastercard.com/api/rest")
        self.api_version = "100"

        if not self.merchant_id or not self.api_password:
            raise ValueError("Missing MASTERCARD_MERCHANT_ID or MASTERCARD_API_PASSWORD.")

    def _get_headers(self) -> Dict[str, str]:
        """Constructs Basic Auth headers strictly for MPGS."""
        username = f"merchant.{self.merchant_id}"
        credentials = f"{username}:{self.api_password}"
        encoded_credentials = base64.b64encode(credentials.encode()).decode()
        return {
            "Authorization": f"Basic {encoded_credentials}",
            "Content-Type": "application/json"
        }

    def _send_request(self, method: str, endpoint: str, payload: Dict = None) -> Dict:
        #Helper to send HTTP requests to MPGS REST API.
        url = f"{self.base_url}/version/{self.api_version}/merchant/{self.merchant_id}/{endpoint}"
        
        try:
            response = requests.request(
                method=method,
                url=url,
                headers=self._get_headers(),
                json=payload,
                timeout=30
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.HTTPError as e:
            # return the actual API error response for easier debugging
            try:
                return {"error": response.json(), "status_code": response.status_code}
            except ValueError:
                return {"error": str(e), "status_code": response.status_code}

    def create_token(self, card_number: str, expiry_month: str, expiry_year: str) -> Dict:
        """
        Securely stores card details and returns a token.
        """
        # Generate a unique token ID for this new card
        token_id = uuid.uuid4().hex
        endpoint = f"token/{token_id}"

        payload = {
            "sourceOfFunds": {
                "type": "CARD",
                "provided": {
                    "card": {
                        "number": card_number,
                        "expiry": {
                            "month": expiry_month,
                            "year": expiry_year
                        }
                    }
                }
            }
        }

        response = self._send_request("PUT", endpoint, payload)
        
        # If successful, return the token ID (and masked card data if needed)
        if response.get("result") == "SUCCESS":
            return {
                "status": "success",
                "token": token_id,
                "masked_card": response.get("sourceOfFunds", {}).get("provided", {}).get("card", {}).get("number")
            }
        return response

    def authorize(self, order_id: str, amount: float, currency: str, token: str, cvv: str = None) -> Dict:
        """
        Verifies funds and places a hold (Auth) on the card using a Token.
        """
        # Generate a unique transaction ID for the authorization
        txn_id = f"auth-{uuid.uuid4().hex[:12]}"
        endpoint = f"order/{order_id}/transaction/{txn_id}"

        payload = {
            "apiOperation": "AUTHORIZE",
            "order": {
                "amount": str(amount),
                "currency": currency
            },
            "sourceOfFunds": {
                "type": "CARD",
                "token": token
            }
        }

        # If CVV is provided, include it for higher security/approval rate
        if cvv:
            payload["sourceOfFunds"]["provided"] = {
                "card": {"securityCode": cvv}
            }

        return self._send_request("PUT", endpoint, payload)

    def pay(self, order_id: str, amount: float, currency: str, transaction_id: str = None, token: str = None) -> Dict:

        # Generate a new transaction ID for this Capture/Sale
        new_txn_id = f"pay-{uuid.uuid4().hex[:12]}"
        endpoint = f"order/{order_id}/transaction/{new_txn_id}"

        payload = {
            "order": {
                "amount": str(amount),
                "currency": currency
            }
        }

        if transaction_id:
            # --- Capture Mode ---
            # Captures a previously authorized transaction
            payload["apiOperation"] = "CAPTURE"
            payload["transaction"] = {
                "reference": transaction_id
            }
        elif token:
            # --- Sale Mode (Direct Pay) ---
            # Charges the token immediately without prior auth
            payload["apiOperation"] = "PAY"
            payload["sourceOfFunds"] = {
                "type": "CARD",
                "token": token
            }
        else:
            return {"error": "Missing requirements. Provide 'transaction_id' to Capture or 'token' to Pay (Sale)."}

        return self._send_request("PUT", endpoint, payload)
