"""Observe one already-running Windows EXE by its Windows process ID.

No application content, keystrokes, microphone or clipboard is sampled.
Use a dedicated profile, then hide or show the pet before each five-minute run.
"""
import argparse
import csv
import json
from pathlib import Path
import platform
import statistics
import time
import psutil


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--pid',type=int,required=True)
    parser.add_argument('--seconds',type=int,default=300)
    parser.add_argument('--phase',choices=('visible','hidden'),required=True)
    parser.add_argument('--evidence',type=Path,required=True)
    args=parser.parse_args()
    args.evidence.mkdir(parents=True,exist_ok=True)
    proc=psutil.Process(args.pid)
    count=psutil.cpu_count() or 1
    rows=[]
    proc.cpu_percent(None)
    started=time.monotonic()
    with (args.evidence/f'{args.phase}.csv').open('w',encoding='utf-8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=('seconds','cpu_one_core_percent','cpu_normalized_percent','rss_mib','threads','handles'))
        writer.writeheader()
        while time.monotonic()-started < args.seconds:
            time.sleep(2)
            cpu=proc.cpu_percent(None)
            row=dict(seconds=round(time.monotonic()-started,2),cpu_one_core_percent=cpu,
                     cpu_normalized_percent=round(cpu/count,4),rss_mib=round(proc.memory_info().rss/1024**2,3),
                     threads=proc.num_threads(),handles=proc.num_handles())
            rows.append(row)
            writer.writerow(row)
            stream.flush()
            if len(rows)%30==0:
                print(json.dumps(row),flush=True)
    values=sorted(row['cpu_normalized_percent'] for row in rows)
    result=dict(scope='Final Windows EXE under Wine; not native Windows performance',
                phase=args.phase,exe=proc.exe(),pid=args.pid,seconds=rows[-1]['seconds'],samples=len(rows),
                logical_cores=count,platform=platform.platform(),cpu_median=statistics.median(values),
                cpu_p95=values[round((len(values)-1)*.95)],
                cpu_one_core_median=statistics.median(row['cpu_one_core_percent'] for row in rows),
                rss_median_mib=statistics.median(row['rss_mib'] for row in rows),
                rss_peak_mib=max(row['rss_mib'] for row in rows),rss_growth_mib=round(rows[-1]['rss_mib']-rows[0]['rss_mib'],3),
                native_windows_validation=False)
    (args.evidence/f'{args.phase}.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result),flush=True)


if __name__=='__main__':
    main()
