"""
ES strategy service backed by Build Alpha rules.

Mirrors `es_random` allocation shape: {conId: -1|0|+1}.
Pulls daily bars from IB, evaluates `buildalpha_signal`, returns target exposure.
"""

from datetime import datetime, timedelta
from google.cloud.logging.handlers import ContainerEngineHandler
from ib_insync import IB, Future
import logging
from math import isnan
from os import environ

from strategies.buildalpha_signal import Bar, signal_from_bars


# setup logging
module_logger = logging.getLogger('strategy-api.es-buildalpha')
module_logger.setLevel(logging.DEBUG)
module_logger.addHandler(ContainerEngineHandler())

# get environment variables
GATEWAY = environ.get('GATEWAY', default='ib-gw-paper')
BAR_SIZE = environ.get('BAR_SIZE', default='1 day')
HISTORY_DURATION = environ.get('HISTORY_DURATION', default='2 Y')
WHAT_TO_SHOW = environ.get('WHAT_TO_SHOW', default='TRADES')
USE_RTH = environ.get('USE_RTH', default='1') == '1'

# define specs of contracts used
CONTRACT_SPECS = {
    'ES': {
        'months': ['H', 'M', 'U', 'Z'],
        'exchange': 'GLOBEX',
        'currency': 'USD'
    }
}

# instantiate ib-insync IB gateway
ib_gw = IB()


def get_contracts(series, n):
    """
    Requests contract details for a series of futures

    :param series: ticker symbol (str)
    :param n: number of consecutive contracts (int)
    :return: list of Contract
    """
    contract_years = [str(datetime.now().year + i)[-1] for i in range(2)]
    contract_symbols = [series + m + y for y in contract_years for m in CONTRACT_SPECS[series]['months']]

    module_logger.info('Requesting contract details for {}...'.format(contract_symbols))
    contract_details = {}
    for symbol in contract_symbols:
        cd = ib_gw.reqContractDetails(Future(localSymbol=symbol,
                                             exchange=CONTRACT_SPECS[series]['exchange'],
                                             currency=CONTRACT_SPECS[series]['currency']))
        contract_details[symbol] = cd[0].contract if len(cd) > 0 else None

    contracts = {
        k: v for k, v in contract_details.items()
        # roll over 6 days prior to expiry
        if v is not None and v.lastTradeDateOrContractMonth > (datetime.now() + timedelta(days=6)).strftime('%Y%m%d')
    }

    return [contracts[k] for k in [k for k in contract_symbols if k in contracts.keys()][:n]]


def get_bars(contract):
    """
    Historical bars for Build Alpha-style signal evaluation.

    :param contract: ib_insync.Contract
    :return: list[Bar]
    """
    module_logger.info(
        'Requesting {} {} bars for {}...'.format(HISTORY_DURATION, BAR_SIZE, contract.localSymbol)
    )
    bars = ib_gw.reqHistoricalData(
        contract,
        endDateTime='',
        durationStr=HISTORY_DURATION,
        barSizeSetting=BAR_SIZE,
        whatToShow=WHAT_TO_SHOW,
        useRTH=USE_RTH,
        formatDate=1,
    )
    return [
        Bar(
            open=float(b.open),
            high=float(b.high),
            low=float(b.low),
            close=float(b.close),
            volume=float(b.volume) if b.volume == b.volume else 0.0,
        )
        for b in bars
        if not any(isnan(x) for x in (b.open, b.high, b.low, b.close))
    ]


def main():
    """
    Build Alpha ES allocation signal for the front-month contract.

    :return: allocation/strategy signal (dict)
    """
    ib_gw.connect(GATEWAY, 4003, 1)

    try:
        # Prefer delayed/frozen data if live feed is unavailable (paper / research).
        ib_gw.reqMarketDataType(3)

        es = get_contracts('ES', 1)
        if not es:
            raise RuntimeError('No eligible ES contract found')

        bars = get_bars(es[0])
        signal = signal_from_bars(bars)
        allocation = {es[0].conId: signal}
        module_logger.debug(
            'ES {} bars={} signal={} allocation={}'.format(
                es[0].localSymbol, len(bars), signal, allocation
            )
        )
        return allocation
    finally:
        ib_gw.disconnect()


if __name__ == '__main__':
    main()
