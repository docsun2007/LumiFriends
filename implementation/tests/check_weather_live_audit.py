"""Real Open-Meteo geocoding -> forecast -> UI -> four-character audit.

Only public weather endpoints are contacted. Raw provider JSON, timestamps and
source URLs are saved separately from assertions; no injected weather is used.
"""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import sys
import tempfile
import time
from urllib.parse import parse_qs, urlsplit

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest

from check_companion_flow import capture, controller
from check_qt import until
from lumi_friends.behavior import CHARACTERS
from lumi_friends.data import Store, init_logging
from lumi_friends.weather import CODE_CATEGORY, convert_temp, local_timestamp, provider_day, rows_by_time


def verify(c, evidence):
    transport = c.http.request
    responses = []
    def traced(key, url, complete, **kwargs):
        def finish(raw, status, error, retry):
            index = len(responses)
            record = dict(url=url, key=key, fetched_at_utc=datetime.now(timezone.utc).isoformat(),
                          status=status, error=error, bytes=len(raw))
            responses.append(record)
            (evidence/f'request-{index:02d}.json').write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
            (evidence/f'response-{index:02d}.json').write_bytes(raw)
            complete(raw, status, error, retry)
        return transport(key, url, finish, **kwargs)
    c.http.request = traced
    found = []
    c.weather.found.connect(lambda cities, error: found.append((cities, error)))
    selected = []
    for query, timezone_name in [('青岛', None), ('Qingdao', 'Asia/Shanghai'), ('Vancouver', 'America/Vancouver')]:
        before = len(found)
        c.weather.search(query)
        until(lambda: len(found) > before, 20)
        cities, error = found[-1]
        if timezone_name is not None:
            assert cities and not error, (query, error)
            city = next(city for city in cities if city['timezone'] == timezone_name)
            selected.append(city)
        elif not cities:
            assert '没有匹配' in error, ('Chinese search failed for a transport reason', error)
    summaries = []
    for city in selected:
        c.weather.add(city)
        c.weather.set_active(city['id'])
        until(lambda: c.weather.record()[0] is not None or city['id'] in c.weather.error, 22)
        assert city['id'] not in c.weather.error, c.weather.error
        data, age, state = c.weather.record()
        assert state == 'fresh' and c.weather.preview is None
        assert data['current_units']['temperature_2m'] == '°C'
        assert len(list(rows_by_time(data['daily']))) >= 7
        future = [row for row in rows_by_time(data['hourly']) if row['time'] >= time.time()]
        assert len(future) >= 24
        assert c.weather.environment.category == CODE_CATEGORY.get(data['current']['weather_code'], 'unknown')
        c.open_center('weather')
        c.center.watching_active = True
        c.center.weather_update()
        c.sync_weather()
        card = c.center.weather_card.text()
        assert city['name'] in card and '气象模型' in card
        assert convert_temp(data['current'].get('temperature_2m')) in card
        assert local_timestamp(data['current']['time'], city) in card
        assert c.center.hour_table.rowCount() >= 24 and c.center.day_table.rowCount() == 7
        # Three nonadjacent forecast rows must display the actual returned values.
        for index in (0, 11, 23):
            assert c.center.hour_table.item(index, 0).text() == local_timestamp(future[index]['time'], city, '%m-%d %H:%M %Z')
            assert c.center.hour_table.item(index, 2).text() == convert_temp(future[index].get('temperature_2m'))
        expected = c.weather.environment
        requests_before_roles = len(responses)
        for role in CHARACTERS:
            c.switch_role(role)
            c.sync_weather()
            assert c.behavior.environment == expected
        assert len(responses) == requests_before_roles, 'Role switching must reuse the current weather snapshot'
        c.show_pet()
        c.pet.repaint()
        QTest.qWait(30)
        assert not c.pet.capsule.isEmpty()
        c.center.route('home')
        QTest.mouseClick(c.pet, Qt.MouseButton.LeftButton, pos=c.pet.capsule.center().toPoint())
        assert c.center.stack.currentWidget() == c.center.pages['weather']
        c.s['weather_capsule'] = False
        c.pet.repaint()
        assert c.pet.capsule.isEmpty() and c.pet.isVisible()
        c.s['weather_capsule'] = True
        c.pet.repaint()
        capture(c.center, evidence, 'live-'+city['id']+'-weather')
        summaries.append(dict(city=city, state=state, age_seconds=age,
                              model_time=data['current']['time'], fetched=c.weather.cache[city['id']]['fetched'],
                              current=data['current'], canonical_units=data['current_units'],
                              source_units=data.get('source_units'), environment=vars(expected),
                              displayed_hour_rows=c.center.hour_table.rowCount(), displayed_day_rows=c.center.day_table.rowCount()))
    c.weather.move(selected[1]['id'], -1)
    assert c.weather.cities()[0]['id'] == selected[1]['id']
    c.weather.remove(selected[0]['id'])
    assert c.weather.city()['id'] == selected[1]['id'] and len(c.weather.cities()) == 1
    restored = Store(c.store.directory)
    try:
        assert restored.settings['cities'] == c.weather.cities()
        assert restored.settings['active_city'] == selected[1]['id']
    finally:
        restored.close()
    return dict(status='PASS', at_utc=datetime.now(timezone.utc).isoformat(), platform=sys.platform,
                qt_platform=c.app.platformName(), live_open_meteo=True, mock_weather=False,
                searches=3, verified_cities=summaries, request_count=len(responses),
                native_windows_validation=False, four_character_environment_consistency=True,
                capsule_click_and_hide=True, city_add_move_remove_persistence=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence', type=Path, default=Path('reports/v1.1.1/weather-live'))
    args = parser.parse_args()
    args.evidence.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    with tempfile.TemporaryDirectory(prefix='Lumi-weather-live-') as temp, ExitStack() as stack:
        root = Path(temp)
        init_logging(root)
        stack.callback(logging.shutdown)
        c = controller(app, root)
        try:
            result = verify(c, args.evidence)
        except Exception as exc:
            result = dict(status='FAIL', live_open_meteo=True, platform=sys.platform,
                          error=type(exc).__name__+': '+str(exc))
            (args.evidence/'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
            raise
        finally:
            c.shutdown()
    (args.evidence/'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
