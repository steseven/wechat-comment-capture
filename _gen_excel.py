#!/usr/bin/env python3
"""Export captured WeChat comments to XLSX when openpyxl is available, otherwise CSV."""

import csv
import json
import sys
from pathlib import Path

try:
    from openpyxl import Workbook  # type: ignore
except Exception:
    Workbook = None


def flatten_rows(payload):
    api = payload.get("api_response") if isinstance(payload.get("api_response"), dict) else payload
    comments = api.get("elected_comment") or api.get("comments") or []
    rows = []
    top_idx = 0
    for comment in comments:
        top_idx += 1
        rows.append([
            top_idx,
            "top",
            "",
            comment.get("nick_name", ""),
            comment.get("content", ""),
            comment.get("create_time", ""),
            comment.get("like_num", 0),
            comment.get("content_id", ""),
            "",
            "",
            comment.get("reply_new", {}).get("reply_total_cnt", 0),
        ])
        replies = (comment.get("reply_new") or {}).get("reply_list") or []
        for reply_idx, reply in enumerate(replies, start=1):
            rows.append([
                top_idx,
                "reply",
                reply_idx,
                reply.get("nick_name", ""),
                reply.get("content", ""),
                reply.get("create_time", ""),
                reply.get("reply_like_num", reply.get("like_num", 0)),
                reply.get("content_id", ""),
                reply.get("reply_to_nick_name", ""),
                comment.get("content_id", ""),
                "",
            ])
    return rows


def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: _gen_excel.py input.json output.xlsx")

    src = Path(sys.argv[1])
    out = Path(sys.argv[2])
    data = json.loads(src.read_text(encoding="utf-8"))
    rows = flatten_rows(data)
    headers = ["top_index", "type", "reply_index", "author", "content", "create_time", "likes", "content_id", "reply_to", "parent_content_id", "reply_total_cnt"]

    if Workbook is not None:
      wb = Workbook()
      ws = wb.active
      ws.title = "comments"
      ws.append(headers)
      for row in rows:
          ws.append(row)
      wb.save(out)
      print(str(out))
      return

    csv_out = out.with_suffix('.csv')
    with csv_out.open('w', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(rows)
    print(str(csv_out))


if __name__ == '__main__':
    main()
