"""Sample one app process over a short bounded period and record raw counters."""
import argparse
import csv
from pathlib import Path
import time

import psutil

parser = argparse.ArgumentParser()
parser.add_argument('pid',type=int)
parser.add_argument('output',type=Path)
parser.add_argument('--duration',type=int,default=20)
parser.add_argument('--state',default='visible')
args = parser.parse_args()
process = psutil.Process(args.pid)
process.cpu_percent(None)
start = time.monotonic()
with args.output.open('a',encoding='utf-8',newline='') as stream:
    writer = csv.writer(stream)
    if args.output.stat().st_size == 0:
        writer.writerow(('state','seconds','cpu_percent_of_one_core','linux_rss_mib'))
    for _ in range(args.duration):
        time.sleep(1)
        writer.writerow((args.state,round(time.monotonic()-start,2),process.cpu_percent(None),
                         round(process.memory_info().rss/(1024*1024),2)))
