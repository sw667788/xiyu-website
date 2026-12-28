# -*- coding: utf-8 -*-
"""染厂跟单环节时间填报 — 官网 Vercel 后端（Flask 单入口 + query 分发）。

并入 xiyu-website（~/guanwang）后随 GitHub push 自动构建，
公网地址：https://www.xiyutex.com/dye-fill/
后端入口：https://www.xiyutex.com/api/dye_fill

参考 api/express_fill.py 的落地方式：不依赖 rewrites，避免 Vercel Python 路径改写坑。
飞书凭据从 Vercel 环境变量 FEISHU_APP_ID / FEISHU_APP_SECRET 读取（官网项目已配置）。

GET  /api/dye_fill?r=data   拉取填报数据（白坯登记订单对应颜色明细行）
POST /api/dye_fill          body={record_id, dates:{环节: YYYY-MM-DD|""}} 写回飞书
"""
import concurrent.futures
import datetime as dt
import json
import os
import threading
import time
import urllib.parse
import urllib.request

from flask import Flask, jsonify, request

APP = "I9a0bYkaJaoYSWsIjnncgb6mnVe"
TID = "tblip37YFquoG9y8"
REG_TID = "tblj1nuuvb42vZ1R"
DYE = ["白胚到厂", "开卡", "配桶", "前处理结束", "复样", "染色日期"]
PEOPLE = ["彭俊博", "张西政", "裴泽伟", "赵家亮", "待分配"]
OU_NAME = {
    "ou_4339b0cd9389893e0b6cb43afe811b72": "彭俊博",
    "ou_0ba08bb5b131c7dc472ec03e6e33ce2e": "张西政",
    "ou_ec1dcc8195ffce97bd889791fc28ce06": "裴泽伟",
    "ou_b779e758960254ca1b1ddde298dec0aa": "赵家亮",
}
TZ8 = dt.timezone(dt.timedelta(hours=8))
BASE = "https://open.feishu.cn/open-apis"
# 可选访问口令：留空则不鉴权（与 express_fill 一致）；如需收紧，填随机串并在链接带 ?token=
ACCESS_TOKEN = os.environ.get("DYE_FILL_TOKEN", "")

app = Flask(__name__)
_LOCK = threading.Lock()
_CACHE = {"token": "", "token_ts": 0.0, "data": None, "data_ts": 0.0}
TOKEN_TTL = 3000      # tenant_access_token 缓存 50 分钟（飞书有效期 2 小时）
DATA_TTL = 120        # 填报数据缓存 2 分钟，避免每次打开页面都串行拉飞书两张表


def _tenant_token():
    now = time.time()
    with _LOCK:
        if _CACHE["token"] and now - _CACHE["token_ts"] < TOKEN_TTL:
            return _CACHE["token"]
    aid = os.environ.get("FEISHU_APP_ID") or ""
    sec = os.environ.get("FEISHU_APP_SECRET") or ""
    if not aid or not sec:
        try:
            cfg = json.load(open(os.path.expanduser("~/.openclaw/openclaw.json"), encoding="utf-8"))
            f = cfg["channels"]["feishu"]
            aid, sec = f["appId"], f["appSecret"]
        except Exception:
            raise RuntimeError("缺少飞书凭据（FEISHU_APP_ID / FEISHU_APP_SECRET）")
    body = json.dumps({"app_id": aid, "app_secret": sec}).encode("utf-8")
    req = urllib.request.Request(f"{BASE}/auth/v3/tenant_access_token/internal", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        out = json.loads(r.read().decode("utf-8"))
    tok = out.get("tenant_access_token")
    if not tok:
        raise RuntimeError("tenant_access_token 获取失败")
    with _LOCK:
        _CACHE["token"] = tok
        _CACHE["token_ts"] = time.time()
    return tok


def _http(method, url, token, payload=None, timeout=25):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json; charset=utf-8"}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _fetch_table(tok, tid):
    items, pt = [], ""
    while True:
        url = f"{BASE}/bitable/v1/apps/{APP}/tables/{tid}/records?page_size=500"
        if pt:
            url += "&page_token=" + urllib.parse.quote(pt)
        out = _http("GET", url, tok)
        if out.get("code") != 0:
            raise RuntimeError("拉取飞书表失败：" + json.dumps(out, ensure_ascii=False)[:200])
        data = out.get("data") or {}
        items.extend(data.get("items") or [])
        if not data.get("has_more"):
            break
        pt = data.get("page_token") or ""
        if not pt:
            break
    return items


def _text(v):
    if v is None:
        return ""
    if isinstance(v, dict):
        return str(v.get("text") or v.get("name") or "")
    if isinstance(v, list):
        return "".join(_text(x) for x in v)
    return str(v)


def _norm(v):
    return _text(v).strip().rstrip(".")


def _to_datestr(v):
    if not v:
        return ""
    try:
        ms = int(v)
    except (TypeError, ValueError):
        return ""
    return dt.datetime.fromtimestamp(ms / 1000, TZ8).date().isoformat()


def _to_ms(s):
    return int(dt.datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=TZ8).timestamp() * 1000)


def _person_names(v):
    if not isinstance(v, list):
        return []
    return [str(x.get("name") or OU_NAME.get(x.get("id"), "")) for x in v if isinstance(x, dict)]


def _data(tok):
    # 两张飞书表并发拉取，避免串行等待翻倍
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        f_reg = ex.submit(_fetch_table, tok, REG_TID)
        f_det = ex.submit(_fetch_table, tok, TID)
        reg, details = f_reg.result(), f_det.result()
    reg_orders = {_norm(r["fields"].get("所属订单")) for r in reg
                  if _norm(r["fields"].get("所属订单"))}
    rows = []
    for r in details:
        f = r["fields"]
        oid = _norm(f.get("所属订单"))
        if oid not in reg_orders:
            continue
        names = _person_names(f.get("染厂跟单"))
        rows.append({
            "rid": r.get("record_id") or r.get("id"),
            "order": oid,
            "color": str(f.get("客户颜色") or "").strip(),
            "product": str(f.get("品名") or "").strip(),
            "tella": names[0] if names else "待分配",
            "dates": {c: _to_datestr(f.get(c)) for c in DYE},
        })
    rows.sort(key=lambda x: (x["order"], x["color"], x["product"]))
    return {"today": dt.datetime.now(TZ8).date().isoformat(),
            "people": PEOPLE, "stages": DYE, "rows": rows}


def get_data():
    now = time.time()
    with _LOCK:
        if _CACHE["data"] is not None and now - _CACHE["data_ts"] < DATA_TTL:
            d = dict(_CACHE["data"])
            d["today"] = dt.datetime.now(TZ8).date().isoformat()
            return d
    d = _data(_tenant_token())
    with _LOCK:
        _CACHE["data"] = d
        _CACHE["data_ts"] = time.time()
    return d


def _put_dates(tok, rid, dates):
    fields = {}
    for stage, val in dates.items():
        if stage not in DYE:
            raise ValueError("非染厂环节：" + str(stage))
        if val:
            dt.datetime.strptime(val, "%Y-%m-%d")
        fields[stage] = _to_ms(val) if val else None
    out = _http("PUT", f"{BASE}/bitable/v1/apps/{APP}/tables/{TID}/records/{rid}",
                tok, {"fields": fields})
    if out.get("code") != 0:
        raise RuntimeError("飞书返回 %s: %s" % (out.get("code"), out.get("msg")))
    chk = _http("GET", f"{BASE}/bitable/v1/apps/{APP}/tables/{TID}/records/{rid}", tok)
    got = chk.get("data", {}).get("fields") or {}
    for stage, val in fields.items():
        if (got.get(stage) or None) != val:
            raise RuntimeError("回读校验不一致：" + stage)
    return out


@app.route("/api/dye_fill", methods=["GET", "POST"])
def entry():
    try:
        if ACCESS_TOKEN:
            got = request.args.get("token") or request.headers.get("X-Auth-Token") or ""
            if got != ACCESS_TOKEN:
                return jsonify({"ok": False, "error": "访问口令不正确"}), 403
        if request.method == "POST":
            body = request.get_json(force=True, silent=True) or {}
            rid = str(body.get("record_id") or "").strip()
            dates = body.get("dates")
            if not rid:
                return jsonify({"ok": False, "error": "缺少 record_id"}), 400
            if not isinstance(dates, dict) or not dates:
                return jsonify({"ok": False, "error": "缺少日期数据"}), 400
            _put_dates(_tenant_token(), rid, dates)
            with _LOCK:
                _CACHE["data"] = None
                _CACHE["data_ts"] = 0.0
            return jsonify({"ok": True, "record_id": rid})
        if request.args.get("r") == "data":
            return jsonify({"ok": True, "data": get_data()})
        return jsonify({"ok": False, "error": "未知请求"}), 400
    except Exception as e:
        return jsonify({"ok": False, "error": repr(e)}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8084")), debug=False)
