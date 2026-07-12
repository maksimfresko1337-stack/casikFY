import asyncio

from pytoniq.liteclient import LiteBalancer
from pytoniq.contract import WalletV3R2
from pytoniq_core import Cell, StateInit


MNEMONIC = "replace me with real mnemonic"


async def create_ls_client():
    client = LiteBalancer.from_mainnet_config(trust_level=2)
    await client.start_up()
    return client


def marketapp_api_request():
    # replace with real API request
    return {
        "transaction": {
            "validUntil": 1764014734,
            "messages": [{
                "address": "EQBPojpAl-tw7yYmwII81pScGLsOgsoZ37M5MDVxeZJjAQ53",
                "amount": "280000000",
                "payload": "te6ccgEBAQEAbwAA2e3Nq2kspll9ikz1vqyhg2LKMBCI0jN4GZF60k1WZ47vPVGHJ3wAyIFADlpgVhITscp1ra0z5kz0zvIxj+2XAdRxCooDQExLQAAAFRgAZNb6f6KbtSjWaZ0AMGf+uYBre1b6rN2QK8/YOLSM07Q=",
                "stateInit": None
            }]
        }
    }


def parse_api_response(response):
    message = response["transaction"]["messages"][0]

    address = message["address"]
    amount = int(message["amount"])
    body = Cell.one_from_boc(message["payload"])
    state_init = StateInit.deserialize(Cell.one_from_boc(message["stateInit"]).begin_parse()) if message.get("stateInit") else None
    return address, amount, body, state_init


async def send_tx_example():
    response = marketapp_api_request()
    address, amount, body, state_init = parse_api_response(response)

    client = await create_ls_client()
    # choose wallet version you need
    wallet: WalletV3R2 = await WalletV3R2.from_mnemonic(client, mnemonics=MNEMONIC)
    await wallet.transfer(destination=address, amount=amount, body=body, state_init=state_init)


if __name__ == "__main__":
    asyncio.run(send_tx_example())
