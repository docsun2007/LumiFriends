"""Open-Meteo transport, forecasting and semantic weather state."""
from dataclasses import dataclass
import copy
from datetime import datetime, timezone
import json
import logging
import math
import os
from pathlib import Path
import random
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import getproxies_environment, proxy_bypass_environment
from zoneinfo import ZoneInfo

from PySide6.QtCore import QByteArray, QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import (QNetworkAccessManager, QNetworkProxy, QNetworkProxyFactory, QNetworkRequest,
                                QSslCertificate, QSslConfiguration)

from .data import atomic_json, config

RULES = config('weather_rules')
NAMES = dict(clear='晴或少云', cloudy='多云或阴', fog='雾', drizzle='毛毛雨',
             freezing_rain='冻雨', rain='雨', snow='雪', thunderstorm='雷暴', unknown='暂无天气')
CODE_CATEGORY = {code: category for category, codes in RULES['categories'].items() for code in codes}
RAIN = frozenset(('rain', 'drizzle', 'freezing_rain', 'thunderstorm'))
FRESHNESS = RULES['freshness']


def number(value, low=-math.inf, high=math.inf):
    if type(value) in (int, float) and math.isfinite(value) and low <= value <= high:
        return value
    return None


def wind_speed(value, unit):
    value = number(value, 0, 500)
    if value is None:
        return None
    multiplier = {'m/s': 1, 'km/h': 1 / 3.6, 'mph': .44704, 'kn': .514444}.get(unit)
    return value * multiplier if multiplier is not None else None


def convert_temp(value, unit='celsius'):
    value = number(value)
    if value is None:
        return '暂无'
    return f'{value * 1.8 + 32:.0f} °F' if unit == 'fahrenheit' else f'{value:.0f} °C'


def measured(value, unit='', precision=0):
    value = number(value)
    return '暂无' if value is None else f'{value:.{precision}f}{unit}'


def rows_by_time(series):
    if not isinstance(series, dict) or not isinstance(series.get('time'), list):
        return
    for index, timestamp in enumerate(series['time']):
        if number(timestamp, 0) is not None:
            yield {key: values[index] if len(values) > index else None
                   for key, values in series.items() if isinstance(values, list)}


def normalize_snapshot(snapshot):
    """Validate provider scalars and normalize measurements before any consumer.

    API request units are a preference, not proof of response units. Preserve
    source units for diagnostics; unknown/missing measurement units mean unknown
    values, never fabricated zeroes or temperatures interpreted in the wrong unit.
    """
    if (not isinstance(snapshot, dict) or not isinstance(snapshot.get('current'), dict)
            or not isinstance(snapshot.get('current_units'), dict)):
        raise ValueError('Missing weather current data or units')
    result = copy.deepcopy(snapshot)
    if (number(result['current'].get('time'), 0, 253402214400) is None
            or result['current_units'].get('time') not in ('unixtime', 's')):
        raise ValueError('Invalid weather model timestamp or time unit')
    original_units = {}

    def normalize(value, field, unit):
        if field in ('time', 'sunrise', 'sunset'):
            return number(value, 0, 253402214400) if unit in ('unixtime', 's') else None
        if field == 'weather_code':
            return value if type(value) is int and 0 <= value <= 999 else None
        if field == 'is_day':
            return value if type(value) is int and value in (0, 1) else None
        value = number(value)
        if value is None:
            return None
        if field.startswith('temperature_2m') or field == 'apparent_temperature':
            if unit in ('°F', 'fahrenheit'):
                value = (value-32)/1.8
            elif unit not in ('°C', 'celsius'):
                return None
            return number(value, -100, 90)
        if field.startswith(('wind_speed_', 'wind_gusts_')):
            return wind_speed(value, unit)
        if field in ('precipitation', 'precipitation_sum', 'rain', 'showers', 'snowfall', 'snowfall_sum'):
            multiplier = {'mm': 1, 'cm': 10, 'inch': 25.4, 'in': 25.4}.get(unit)
            if multiplier is None:
                return None
            value *= multiplier / (10 if field.startswith('snowfall') else 1)
            return number(value, 0, 10000)
        if field in ('relative_humidity_2m', 'cloud_cover', 'precipitation_probability',
                     'precipitation_probability_max'):
            return number(value, 0, 100) if unit == '%' else None
        if field == 'wind_direction_10m':
            return number(value, 0, 360) if unit == '°' else None
        return value

    def canonical(field, existing):
        if field.startswith('temperature_2m') or field == 'apparent_temperature':
            return '°C'
        if field.startswith(('wind_speed_', 'wind_gusts_')):
            return 'm/s'
        if field.startswith('snowfall'):
            return 'cm'
        if field in ('precipitation', 'precipitation_sum', 'rain', 'showers'):
            return 'mm'
        return existing

    for section in ('current', 'hourly', 'daily'):
        values = result.get(section)
        if not isinstance(values, dict):
            result[section] = {}
            continue
        units = result.get(section+'_units')
        units = units if isinstance(units, dict) else {}
        original_units[section] = copy.deepcopy(units)
        cleaned, converted_units = {}, {}
        for field, value in values.items():
            unit = units.get(field)
            if section == 'current':
                cleaned[field] = normalize(value, field, unit)
            elif isinstance(value, list):
                cleaned[field] = [normalize(item, field, unit) for item in value]
            converted_units[field] = canonical(field, unit)
        result[section], result[section+'_units'] = cleaned, converted_units
    result['source_units'] = result.get('source_units', original_units)
    result['utc_offset_seconds'] = number(result.get('utc_offset_seconds'), -86400, 86400) or 0
    return result


@dataclass(frozen=True)
class Environment:
    category: str = 'unknown'
    temperature: float | None = None
    wind: float | None = None
    cold: bool = False
    hot: bool = False
    windy: bool = False
    night: bool | None = None
    current: bool = False
    available: bool = False


def classify(snapshot, age, previous=Environment(), custom=None):
    if (not snapshot or not isinstance(snapshot.get('current'), dict)
            or age > FRESHNESS['weather_action_max_age_seconds']):
        return Environment()
    current = snapshot['current']
    units = snapshot.get('current_units', {})
    temp = number(current.get('apparent_temperature'), -100, 90)
    if temp is None:
        temp = number(current.get('temperature_2m'), -100, 90)
    wind = wind_speed(current.get('wind_speed_10m'), units.get('wind_speed_10m', 'm/s'))
    gust = wind_speed(current.get('wind_gusts_10m'), units.get('wind_gusts_10m', 'm/s'))
    thresholds = dict(cold=5, hot=30, wind=8, gust=12)
    if isinstance(custom, dict):
        for name, (low, high) in dict(cold=(-50, 25), hot=(20, 60), wind=(2, 60), gust=(2, 100)).items():
            if number(custom.get(name), low, high) is not None:
                thresholds[name] = custom[name]
    code = current.get('weather_code')
    category = CODE_CATEGORY.get(code, 'unknown') if type(code) is int else 'unknown'
    wind_limit = thresholds['wind'] - 2 if previous.windy else thresholds['wind']
    gust_limit = thresholds['gust'] - 2 if previous.windy else thresholds['gust']
    windy = any(v is not None and v >= limit for v, limit in ((wind, wind_limit), (gust, gust_limit)))
    is_day = current.get('is_day')
    night = is_day == 0 if type(is_day) is int and is_day in (0, 1) else None
    if night is None:
        now = number(current.get('time'), 0)
        day = next((row for row in rows_by_time(snapshot.get('daily'))
                    if now is not None and provider_day(row['time'], snapshot, '%Y-%m-%d')
                    == provider_day(now, snapshot, '%Y-%m-%d')), None)
        if now is not None and day and number(day.get('sunrise'), 0) and number(day.get('sunset'), 0):
            night = not day['sunrise'] <= now < day['sunset']
    return Environment(category, temp, wind,
                       temp is not None and (temp < thresholds['cold'] + 2 if previous.cold else temp <= thresholds['cold']),
                       temp is not None and (temp > thresholds['hot'] - 2 if previous.hot else temp >= thresholds['hot']),
                       windy, night, age <= FRESHNESS['fresh_max_age_seconds'], True)


def rain_hours(snapshot, now, hours=3, probability=None):
    rule = RULES['rain_reminder']
    threshold = probability if probability is not None else rule['probability_percent_gte']
    for hour in rows_by_time(snapshot.get('hourly')):
        if (now < hour['time'] <= now + hours * 3600
                and number(hour.get('precipitation_probability'), 0, 100) is not None
                and number(hour.get('precipitation'), 0) is not None
                and hour['precipitation_probability'] >= threshold
                and hour['precipitation'] >= rule['forecast_precipitation_mm_gte']
                and CODE_CATEGORY.get(hour.get('weather_code')) not in ('snow', 'clear')):
            yield hour


def city_from_result(value):
    timezone_name = value.get('timezone')
    ZoneInfo(timezone_name or '')
    lat, lon = number(value.get('latitude'), -90, 90), number(value.get('longitude'), -180, 180)
    if lat is None or lon is None or not value.get('name'):
        raise ValueError('地点缺少有效坐标')
    return dict(id=str(value['id']), lat=lat, lon=lon, name=value['name'],
                admin=value.get('admin1', ''), country=value.get('country', ''),
                timezone=timezone_name)


def city_label(city):
    return ' · '.join(v for v in (city.get('name'), city.get('admin'), city.get('country'),
                                   city.get('timezone')) if v)


class SystemProxy(QNetworkProxyFactory):
    def queryProxy(self, query):
        host = query.peerHostName()
        if host.lower() in ('localhost','127.0.0.1','::1'):
            return [QNetworkProxy(QNetworkProxy.ProxyType.NoProxy)]
        env = getproxies_environment()
        if proxy_bypass_environment(host, env):
            return [QNetworkProxy(QNetworkProxy.ProxyType.NoProxy)]
        scheme = query.url().scheme()
        raw = env.get(scheme) or env.get('all')
        if raw:
            try:
                proxy = urlsplit(raw if '://' in raw else 'http://'+raw)
                if proxy.hostname and proxy.scheme.lower() in ('http','socks5','socks5h'):
                    proxy_type = (QNetworkProxy.ProxyType.HttpProxy if proxy.scheme == 'http'
                                  else QNetworkProxy.ProxyType.Socks5Proxy)
                    return [QNetworkProxy(proxy_type,proxy.hostname,proxy.port or (80 if proxy.scheme=='http' else 1080),
                                          proxy.username or '',proxy.password or '')]
            except (TypeError,ValueError):
                pass
        return QNetworkProxyFactory.systemProxyForQuery(query)


class Http(QObject):
    """Qt networking shared by weather and AI, with explicit cancellation."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.network = QNetworkAccessManager(self)
        if os.name == 'nt':
            self.proxy = SystemProxy()
            self.network.setProxyFactory(self.proxy)
        else:
            QNetworkProxyFactory.setUseSystemConfiguration(True)
        self.active = {}
        self.ssl = QSslConfiguration.defaultConfiguration()
        ca_file = os.environ.get('SSL_CERT_FILE')
        if ca_file and Path(ca_file).is_file():
            self.ssl.addCaCertificates(QSslCertificate.fromPath(ca_file))

    def request(self, key, url, complete, *, body=None, token=None, chunk=None, timeout=12):
        self.cancel(key)
        request = QNetworkRequest(QUrl(url))
        if request.url().scheme() == 'https':
            request.setSslConfiguration(self.ssl)
        request.setTransferTimeout(int(timeout * 1000))
        request.setRawHeader(b'User-Agent', b'LumiFriends/1.0 (desktop)')
        request.setRawHeader(b'Accept', b'application/json, text/event-stream')
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.SameOriginRedirectPolicy)
        if token:
            request.setRawHeader(b'Authorization', QByteArray(('Bearer ' + token).encode()))
        if body is None:
            reply = self.network.get(request)
        else:
            request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, 'application/json')
            reply = self.network.post(request, QByteArray(json.dumps(body, ensure_ascii=False).encode()))

        data = bytearray()
        alarm = QTimer(reply)
        alarm.setSingleShot(True)
        timed_out = False
        oversized = False

        def read():
            nonlocal oversized
            if reply.bytesAvailable() <= 0:
                return
            incoming = bytes(reply.readAll())
            if not incoming:
                return
            if len(data) + len(incoming) > 8 * 1024 * 1024:
                oversized = True
                reply.abort()
                return
            data.extend(incoming)
            status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            if chunk and status is not None and 200 <= status < 300:
                chunk(incoming)

        def late():
            nonlocal timed_out
            timed_out = True
            reply.abort()

        def done():
            try:
                if self.active.get(key) is not reply:
                    return
                read()
                self.active.pop(key, None)
                alarm.stop()
                status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0
                retry = bytes(reply.rawHeader('Retry-After')).decode('ascii', 'ignore')
                code = reply.error().value
                if oversized:
                    error = '服务响应超过大小限制'
                elif timed_out or code == 4:
                    error = '请求超时'
                elif status and not 200 <= status < 300:
                    error = f'服务返回 HTTP {status}'
                elif code:
                    error = {6: 'TLS 证书验证失败', 3: '无法解析服务地址',
                             1: '无法连接服务'}.get(code, f'网络错误（{code}）')
                else:
                    error = ''
                complete(bytes(data), status, error, retry)
            finally:
                reply.deleteLater()

        self.active[key] = reply
        reply.readyRead.connect(read)
        reply.finished.connect(done)
        alarm.timeout.connect(late)
        alarm.start(int(timeout * 1000))
        return reply

    def cancel(self, key):
        reply = self.active.pop(key, None)
        if reply is not None:
            reply.abort()

    def close(self):
        for key in list(self.active):
            self.cancel(key)


class Weather(QObject):
    changed = Signal()
    environment_changed = Signal(object, object)
    found = Signal(list, str)

    def __init__(self, http, store, parent=None):
        super().__init__(parent)
        self.http, self.store = http, store
        self.settings = store.settings
        self.file = store.directory / 'weather-v1.json'
        try:
            cache = json.loads(self.file.read_text(encoding='utf-8'))
            self.cache = cache['cities'] if cache.get('version') == 1 else {}
            if not isinstance(self.cache, dict):
                self.cache = {}
        except (OSError, ValueError, KeyError, TypeError):
            self.cache = {}
        # Cache files are external data as well. Old known units are normalized;
        # malformed entries are unavailable until a successful fetch replaces them.
        for city_id, item in list(self.cache.items()):
            try:
                item['data'] = normalize_snapshot(item['data'])
            except (ValueError, KeyError, TypeError, AttributeError):
                self.cache.pop(city_id, None)
        self.environment = Environment()
        self.error, self.attempts, self.retry_until = {}, {}, {}
        self.last_request = {}
        self.preview = None
        self.generation = 0
        self.active_retry = QTimer(self)
        self.active_retry.setSingleShot(True)
        self.active_retry.timeout.connect(self.refresh)
        self.poll = QTimer(self)
        self.poll.setInterval(5000)
        self.poll.timeout.connect(self.tick)
        self.poll.start()

    def cities(self):
        return self.settings['cities']

    def city(self, city_id=None):
        if city_id is None:
            city_id = self.settings['active_city']
        return next((city for city in self.cities() if city['id'] == city_id), None)

    def bootstrap(self):
        # Weather starts only after an explicit city choice. Never guess a location.
        if not self.city():
            self.settings['active_city'] = None
        self.store.save()
        self.tick()
        self.changed.emit()

    def add(self, city):
        if not self.city(city['id']):
            self.cities().append(city)
        if not self.city():
            self.set_active(city['id'])
        else:
            self.store.save()
            self.changed.emit()

    def remove(self, city_id):
        self.cities()[:] = [city for city in self.cities() if city['id'] != city_id]
        self.settings['default_city_resolved'] = True
        self.cache.pop(city_id, None)
        self.save_cache()
        if city_id == self.settings['active_city']:
            self.set_active(None)
        else:
            self.store.save()
            self.changed.emit()

    def move(self, city_id, offset):
        city = self.city(city_id)
        if city:
            index = self.cities().index(city)
            new = min(len(self.cities()) - 1, max(0, index + offset))
            self.cities().insert(new, self.cities().pop(index))
            self.store.save()
            self.changed.emit()

    def set_active(self, city_id):
        if city_id is not None and not self.city(city_id):
            return
        if city_id == self.settings['active_city']:
            return
        previous_id = self.settings['active_city']
        if 'weather-active' in self.http.active:
            # A cancelled attempt did not deliver a usable update. Switching
            # back must not strand an uncached city behind the 15-minute poll.
            self.last_request.pop(previous_id, None)
        self.generation += 1
        self.http.cancel('weather-active')
        self.active_retry.stop()
        self.settings['active_city'] = city_id
        self.settings['default_city_resolved'] = True
        self.environment = Environment()
        self.store.save()
        self.update_environment()
        started = self.refresh()
        if city_id is not None and not started and not self.record()[0]:
            now = time.monotonic()
            delay = max(30-(now-self.last_request.get(city_id, -1e10)),
                        self.retry_until.get(city_id, 0)-now, 0)+.1
            self.active_retry.start(min(2_147_480_000, math.ceil(delay*1000)))
        self.changed.emit()

    def search(self, term):
        term = term.strip()
        self.http.cancel('city-search')
        if len(term) < 2:
            self.found.emit([], '请输入至少两个字符')
            return
        endpoint = RULES['geocoding_endpoint']
        url = endpoint + '?' + urlencode(dict(name=term, language='zh', count=15))
        self.http.request('city-search', url, self._search_done)

    def _search_done(self, data, status, error, retry):
        if error:
            self.found.emit([], error)
            return
        try:
            results = json.loads(data).get('results') or []
            cities = []
            for result in results:
                try:
                    cities.append(city_from_result(result))
                except (KeyError, ValueError, TypeError):
                    continue
            self.found.emit(cities, '' if cities else '没有匹配地点。可尝试拼音、英文或手工输入经纬度。')
        except (ValueError, AttributeError, TypeError):
            self.found.emit([], '地点服务返回了无法识别的数据')

    def record(self, city_id=None):
        city_id = city_id or self.settings['active_city']
        if self.preview and city_id == self.settings['active_city']:
            return self.preview, 0, 'test'
        cached = self.cache.get(city_id, {})
        if not isinstance(cached, dict):
            return None, float('inf'), 'unavailable'
        data, fetched = cached.get('data'), number(cached.get('fetched'), 0)
        now = time.time()
        age = max(0, now - fetched) if fetched else float('inf')
        model_time = number(data.get('current', {}).get('time'), 0, 253402214400) if isinstance(data, dict) and isinstance(data.get('current'), dict) else None
        if model_time is not None:
            age = max(age, now-model_time)
        if not isinstance(data, dict) or not isinstance(data.get('current'), dict) or age > FRESHNESS['display_cache_max_age_seconds']:
            return None, age, 'unavailable'
        return data, age, 'stale' if city_id in self.error or age > FRESHNESS['fresh_max_age_seconds'] else 'fresh'

    def set_preview(self, snapshot=None):
        self.preview = snapshot
        self.environment = Environment()
        self.update_environment()
        self.changed.emit()

    def update_environment(self):
        data, age, state = self.record()
        old = self.environment
        self.environment = classify(data, age, old, self.settings['weather_thresholds'])
        if state == 'stale' and self.environment.current:
            from dataclasses import replace
            self.environment = replace(self.environment, current=False)
        if old != self.environment:
            self.environment_changed.emit(old, self.environment)

    def tick(self):
        self.update_environment()
        city = self.city()
        if city and (time.monotonic() - self.last_request.get(city['id'], -1e10)
                     >= self.settings['weather']['refresh_seconds']):
            self.refresh()

    def save_cache(self):
        cutoff = time.time() - FRESHNESS['display_cache_max_age_seconds']
        self.cache = {k: v for k, v in self.cache.items() if isinstance(v, dict)
                      and number(v.get('fetched'), cutoff) is not None}
        try:
            atomic_json(self.file, {'version': 1, 'cities': self.cache})
        except OSError:
            logging.warning('Weather cache write failed')

    def refresh(self, city_id=None, manual=False):
        city = self.city(city_id)
        if not city:
            return False
        city_id = city['id']
        active = city_id == self.settings['active_city']
        key = 'weather-active' if active else 'weather-view'
        now = time.monotonic()
        if (now - self.last_request.get(city_id, -1e10) < 30
                or now < self.retry_until.get(city_id, 0) or key in self.http.active):
            return False
        self.last_request[city_id] = now
        generation = self.generation
        args = {k: ','.join(v) if isinstance(v, list) else v
                for k, v in RULES['request_defaults'].items()}
        args.update(latitude=city['lat'], longitude=city['lon'], timezone=city['timezone'])
        url = RULES['forecast_endpoint'] + '?' + urlencode(args)
        self.http.request(key, url, lambda body, code, error, retry:
                          self._finish(city_id, active, generation, body, code, error, retry))
        self.changed.emit()
        return True

    def _finish(self, city_id, active, generation, body, code, error, retry):
        if not self.city(city_id) or (active and generation != self.generation):
            return
        if not error:
            try:
                snapshot = normalize_snapshot(json.loads(body))
            except (ValueError, TypeError, KeyError, AttributeError):
                error = '天气服务返回了无法识别的数据'
        if error:
            self.error[city_id] = error
            logging.warning('Weather request failed: HTTP=%s status=%s', code, error)
            tries = self.attempts.get(city_id, 0) + 1
            self.attempts[city_id] = tries
            if active and tries <= 2 and (code in (0, 429) or code >= 500):
                delay = 32 * 2 ** (tries - 1) + random.uniform(1, 4)
                if retry:
                    from email.utils import parsedate_to_datetime
                    try:
                        delay = max(delay, int(retry) if retry.isdigit()
                                    else parsedate_to_datetime(retry).timestamp() - time.time())
                    except (TypeError, ValueError, OverflowError):
                        pass
                self.retry_until[city_id] = time.monotonic() + delay
                self.active_retry.start(min(2_147_480_000, math.ceil(delay * 1000)))
        else:
            self.error.pop(city_id, None)
            self.attempts.pop(city_id, None)
            self.retry_until.pop(city_id, None)
            self.cache[city_id] = {'data': snapshot, 'fetched': time.time(), 'source': 'Open-Meteo'}
            self.save_cache()
            logging.info('Weather update succeeded, city identifier %s', city_id)
        if city_id == self.settings['active_city']:
            self.update_environment()
        self.changed.emit()


def local_timestamp(timestamp, city, fmt='%m-%d %H:%M'):
    if not city or number(timestamp, 0) is None:
        return '暂无'
    try:
        return datetime.fromtimestamp(timestamp, ZoneInfo(city['timezone'])).strftime(fmt)
    except (ValueError, OverflowError, OSError, KeyError, TypeError):
        return '暂无'


def provider_day(timestamp, data, fmt='%m-%d'):
    if number(timestamp, 0) is None:
        return '暂无'
    try:
        offset = number(data.get('utc_offset_seconds'), -86400, 86400) or 0
        return datetime.fromtimestamp(timestamp + offset, timezone.utc).strftime(fmt)
    except (ValueError, OverflowError, OSError, TypeError):
        return '暂无'
