"""Timed Windows Qt/Wine resource observation; never a native Windows claim.

Use --seconds 1200 for a twenty-minute mixed run. No AI/audio/clipboard access.
The script saves the exact source hashes loaded at start and one CSV sample per
two seconds. Short invocations are diagnostics, not the duration acceptance.
"""
import argparse
import csv
import gc
import hashlib
import json
import logging
from pathlib import Path
import platform
import statistics
import sys
import tempfile
import time
from types import SimpleNamespace

import psutil
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from lumi_friends.app import Controller, SingleInstance
from lumi_friends.data import init_logging


def percentile(values, fraction):
    return sorted(values)[min(len(values)-1,round((len(values)-1)*fraction))]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--seconds',type=int,default=1200)
    parser.add_argument('--mode',choices=('mixed','idle','hidden'),default='mixed')
    parser.add_argument('--evidence',type=Path,required=True)
    args=parser.parse_args()
    args.evidence.mkdir(parents=True,exist_ok=True)
    source={p.name:hashlib.sha256(p.read_bytes()).hexdigest()
            for p in Path('src/lumi_friends').glob('*.py')}
    app=QApplication([])
    app.setQuitOnLastWindowClosed(False)
    rows=[]
    with tempfile.TemporaryDirectory(prefix='Lumi-stability-') as temporary:
        root=Path(temporary)
        init_logging(root)
        instance=SingleInstance(root)
        assert instance.acquire('show')
        c=Controller(app,root,instance,SimpleNamespace(developer=False,background=False,center=True))
        c.center.hide()
        c.s['behavior']['idle_sleep_after_seconds']=14400
        c.s['companion']['enabled']=False
        if args.mode=='hidden':
            c.hide_pet()
        proc=psutil.Process()
        cores=psutil.cpu_count() or 1
        proc.cpu_percent(None)
        start=time.monotonic()
        last_step=-1
        try:
            with (args.evidence/'samples.csv').open('w',encoding='utf-8',newline='') as stream:
                fields=('seconds','cpu_one_core_percent','cpu_normalized_percent','rss_mib','threads',
                        'handles','visible','animation_timer','role','http_active','tool_dialogs')
                writer=csv.DictWriter(stream,fieldnames=fields)
                writer.writeheader()
                while time.monotonic()-start < args.seconds:
                    elapsed=time.monotonic()-start
                    step=int(elapsed//12)
                    if args.mode=='mixed' and step!=last_step:
                        last_step=step
                        c.switch_role(('penguin','otter','dragon','lumi')[step%4])
                        if step%5==0:
                            c.hide_pet()
                        else:
                            c.show_pet()
                        if step%4==0:
                            c.open_chat()
                            c.chat_window.input.setPlainText('稳定性测试：未发送草稿')
                        elif c.chat_window:
                            c.chat_window.close()
                        if step%7==0:
                            c.open_center(('home','focus','weather','notebook')[step%4])
                        else:
                            c.center.hide()
                    QTest.qWait(2000)
                    elapsed=time.monotonic()-start
                    raw=proc.cpu_percent(None)
                    row=dict(seconds=round(elapsed,2),cpu_one_core_percent=raw,
                             cpu_normalized_percent=round(raw/cores,4),
                             rss_mib=round(proc.memory_info().rss/1024**2,3),
                             threads=proc.num_threads(),handles=proc.num_handles() if sys.platform=='win32' else proc.num_fds(),
                             visible=c.pet.isVisible(),animation_timer=c.pet.timer.isActive(),
                             role=c.behavior.character,http_active=len(c.http.active),tool_dialogs=len(c.tool_dialogs))
                    rows.append(row)
                    writer.writerow(row)
                    stream.flush()
                    if len(rows)%30==0:
                        print(json.dumps(row),flush=True)
                gc.collect()
                final_rss=proc.memory_info().rss/1024**2
            stable=rows[min(15,len(rows)-1):]
            cpu=[r['cpu_normalized_percent'] for r in stable]
            baseline=statistics.median(r['rss_mib'] for r in stable[:30])
            result=dict(status='PASS',scope='Windows Qt under Wine' if sys.platform=='win32' else 'Linux Qt',
                        mode=args.mode,seconds=rows[-1]['seconds'],samples=len(rows),logical_cores=cores,
                        platform=platform.platform(),source_sha256=source,
                        cpu_normalized_median=statistics.median(cpu),cpu_normalized_p95=percentile(cpu,.95),
                        cpu_one_core_median=statistics.median(r['cpu_one_core_percent'] for r in stable),
                        rss_final_mib=round(final_rss,3),rss_growth_mib=round(final_rss-baseline,3),
                        handles_start=stable[0]['handles'],handles_end=stable[-1]['handles'],
                        threads_start=stable[0]['threads'],threads_end=stable[-1]['threads'],
                        note='Synthetic role/show/hide/chat/page interactions; no real audio or AI. Wine metrics cannot establish native Windows performance.')
            if args.mode=='hidden':
                assert not any(r['animation_timer'] for r in rows)
            (args.evidence/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps(result,ensure_ascii=False),flush=True)
        finally:
            c.shutdown()
            logging.shutdown()


if __name__=='__main__':
    main()
