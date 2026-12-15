"""通过 127.0.0.1 复测单用户九题或 256K 长文检索。仅使用 Python 标准库。"""

import argparse
import getpass
import hashlib
import http.client
import json
import random
import re
import statistics
import sys
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter

LRU = "随后用 Python 3.11 标准库实现带过期时间的 LRU 缓存，支持容量限制、读写、主动清理和注入时钟，说明时间复杂度，提供完整单元测试，覆盖过期、覆盖写入、读取刷新顺序、容量淘汰和边界条件。"
SHORT = (
    "用 Python 编写线程安全的文件索引模块，支持增量扫描、SHA-256 去重、SQLite 持久化、单元测试和中文注释，给出完整代码。",
    "请写一篇不少于一千字的中文科普文章，给初中生讲清从水循环到降雨预报的全过程，少用术语，分段举例，不要列表。",
)
WORDS = "red blue green white black small large north south west east day year shop food line car city road house park river sun water cloud tree apple game time room"
REVERSE = "现在只要山谷站、湖畔站、松林站的六位通行码，按这个相反的顺序输出，用英文逗号分隔，不要解释。"

# UTF-8 用户消息哈希，便于离线验证与历史测量完全相同的材料。
HASHES = {
    "task0": "17ab93d644ecd9129d9d44d6cbd75ec00187324f60773ebc1b9e370598b61972",
    "task1": "69563085364d337278650267a1179778534f7ab23dd087325e136c06de856d8e",
    "task2": "ad03e6d7e08c812130eef06700d518f05630461e6d9de0267c4b5b599db3c859",
    "task3": "3e27bb24aaeef0ae9be096590b8d856f18a53e630ea135216024e5035942e9b5",
    "task4": "9d098168332e87199bc171f0fc77886d345044c49b6ccae42456922ab4eda307",
    "task5": "abe9e595b197674bd7a2376b25bee798c87fc026af1b608d23a55a4a8573040d",
    "28k": "de94bb0f9a8eecb2658254ee40a317c0afb10ece80bf52cd855883ff007f33df",
    "28k-1": "5f1f1a23ba92c784063c718dc79f8fd5a2758082c1e9a758c28dd1dc112fbce9",
    "28k-2": "dcdef5fc1a803d9ca3a6d95f2b09ee3bec1caade4488468ff13cde00288803e2",
    "near": "ca79ac9adec122f13c470d6bb559619aa118343a3cb74d1f5c890c1a043d5e3f",
}


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def medium(i):
    suffix = f"-{i}" if i else ""
    nonce = digest("rx6800xt-qwen-prompt-28000" + suffix)[:16]
    rng = random.Random(20261214 + 19 + i)
    code = str(rng.randrange(100000, 1000000))
    # 本次分词校准后的背景词数。保持提示固定，不随对方模板调整。
    n = (27868, 27868, 27872)[i]
    words = rng.choices(WORDS.split(), k=n)
    prompt = (f"{nonce}（记录编号，忽略）\n" + " ".join(words[:n//2]) +
              f"\n唯一校验码：{code}\n" + " ".join(words[n//2:]) +
              "\n请找出日志中标注的唯一校验码。第一行仅输出该六位数字。" + LRU)
    return "28k" + suffix, prompt, 256, [code]


def suite():
    yield medium(0)
    for i in range(6):
        prefix = digest(f"bench-v2-{i}")[:14]
        yield f"task{i}", prefix + "（忽略编号）\n" + SHORT[i % 2], 320, None
    yield medium(1)
    yield medium(2)


def long_document():
    rng = random.Random(74250 + 256)
    codes = [str(v) for v in rng.sample(range(100000, 999999), 3)]
    n = 261445
    words = rng.choices((WORDS + " market ticket order table chair wood train boat mail paper fruit moon stone light bird").split(), k=n)
    body = ["Data record 256\n请阅读下列记录，记住三处站点各自的六位通行码。"]
    start = 0
    for name, code, end in zip(("松林", "湖畔", "山谷"), codes, (n//50, n//2, n*49//50)):
        body.append(" ".join(words[start:end]))
        body.append(f"记录：{name}站的六位通行码是 {code}。")
        start = end
    body.append(" ".join(words[start:]))
    body.append("请找出松林站、湖畔站、山谷站的通行码。第一行只按以上顺序输出三个六位数字，用英文逗号分隔。" + LRU)
    return "near", "\n".join(body), 192, codes


def verify():
    jobs = [*suite(), long_document()]
    if {name: digest(prompt) for name, prompt, _, _ in jobs} != HASHES:
        raise RuntimeError("材料哈希不一致，请检查脚本或 Python 版本。")


@contextmanager
def post(port, key, payload):
    # 固定回环地址，不读取代理环境变量，不跟随重定向。
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=520)
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    try:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        conn.request("POST", "/v1/chat/completions", data, headers)
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"本机 API 返回 HTTP {response.status}。请检查端口、模型名、密钥及窗口。")
        yield response
    finally:
        conn.close()


def generate(args, key, job, prior=()):
    name, prompt, limit, expected = job
    messages = [*prior, {"role": "user", "content": prompt}]
    body = dict(model=args.model, messages=messages, max_tokens=limit, temperature=0, top_p=1.0,
                top_k=1, presence_penalty=0, reasoning_effort="off",
                chat_template_kwargs={"enable_thinking": False}, stream=True,
                stream_options={"include_usage": True})
    usage, timing, chunks = {}, {}, []
    first = finish = None
    before = perf_counter()
    with post(args.port, key, body) as response:
        for line in response:
            if not line.startswith(b"data:"):
                continue
            raw = line[5:].strip()
            if raw == b"[DONE]":
                break
            event = json.loads(raw)
            if event.get("error"):
                raise RuntimeError("流式响应中断，服务端返回错误。")
            usage.update(event.get("usage") or {})
            timing.update(event.get("timings") or {})
            for choice in event.get("choices", []):
                finish = choice.get("finish_reason") or finish
                text = (choice.get("delta") or {}).get("content")
                if text:
                    first = first or perf_counter()
                    chunks.append(text)
        else:
            raise RuntimeError("流式响应缺少 [DONE]。")
        wall_ms = (perf_counter() - before) * 1000
    answer = "".join(chunks)
    if not answer.strip() or not finish:
        raise RuntimeError("没有可见回复或结束标记。")
    digits = re.findall(r"(?<!\d)\d{6}(?!\d)", answer.strip().splitlines()[0])
    cached = timing.get("cache_n", (usage.get("prompt_tokens_details") or {}).get("cached_tokens"))
    row = dict(task=name, sha256=digest(prompt), input=usage.get("prompt_tokens"),
               cached=cached, output=usage.get("completion_tokens", timing.get("predicted_n")),
               ttft_ms=round((first - before) * 1000, 2), wall_ms=round(wall_ms, 2),
               tg=timing.get("predicted_per_second"), decode_ms=timing.get("predicted_ms"),
               retrieval=digits == expected if expected else None,
               reached_limit=finish == "length")
    print(json.dumps(row, ensure_ascii=False), flush=True)
    return row, answer


def report(rows, near):
    faults = []
    for row in rows:
        name = row["task"]
        if row["retrieval"] is False:
            faults.append(name + " 检索失败")
        if name != "followup":
            limit = 192 if name == "near" else 256 if name.startswith("28k") else 320
            if row["cached"] != 0:
                faults.append(name + " 缓存非零或未知")
            if row["output"] != limit or not row["reached_limit"]:
                faults.append(name + " 生成长度或结束标记不一致")
        if name.startswith("28k") and abs((row["input"] or 0) - 28000) > 1:
            faults.append(name + " 输入长度不符")
        if name == "near" and row["input"] != 261632:
            faults.append("近满窗首问输入长度不符")
        if not ((row["tg"] or 0) > 0 and (row["decode_ms"] or 0) > 0):
            faults.append(name + " 缺少服务端解码指标")
    result = {"rows": rows, "issues": faults}
    if not faults and not near:
        result["summary"] = {
            "decode_tps": round(1000 * sum(r["output"] for r in rows) / sum(r["decode_ms"] for r in rows), 2),
            "total_s": round(sum(r["wall_ms"] for r in rows) / 1000, 3),
            "code": statistics.median(r["tg"] for r in rows[1:7:2]),
            "writing": statistics.median(r["tg"] for r in rows[2:7:2]),
            "long": statistics.median(r["tg"] for r in (rows[0], *rows[-2:])),
            "ttft_28k_s": round(statistics.median(r["ttft_ms"] for r in (rows[0], *rows[-2:])) / 1000, 3),
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=18080, type=int, help="本机 HTTP 端口")
    parser.add_argument("--model", default="qwen4-35b-a3b-ud-iq4_xs", help="服务端模型名")
    parser.add_argument("--ask-key", action="store_true", help="从控制台隐藏输入 API 密钥")
    parser.add_argument("--near", action="store_true", help="仅运行近 256K 检索和追问")
    parser.add_argument("--offline", action="store_true", help="仅校验材料，不发请求")
    parser.add_argument("--out", type=Path, help="指定一个不存在的结果 JSON 文件")
    args = parser.parse_args()
    verify()
    if args.offline:
        print("离线校验通过，九题及近满窗首问的 SHA-256 均匹配。")
        return 0
    if not 1 <= args.port <= 65535:
        parser.error("请输入有效端口。")
    if args.out and args.out.exists():
        parser.error("输出文件已存在，请换一个文件名。")
    if args.ask_key and not sys.stdin.isatty():
        parser.error("请在交互式终端中输入密钥。")
    key = getpass.getpass("本机 API 密钥：") if args.ask_key else ""
    if key and (not key.isascii() or not key.isprintable()):
        parser.error("密钥中存在非法字符。")
    with post(args.port, key, dict(model=args.model, messages=[{"role": "user", "content":
              "请计算 74 加 29，只输出结果数字。"}], temperature=0, reasoning_effort="off", max_tokens=16)) as resp:
        warm = json.load(resp)["choices"][0]["message"]["content"].strip()
    if not re.fullmatch(r"103[。.]?", warm):
        raise RuntimeError("预热算术题未通过，请先检查模型和模板。")
    if args.near:
        job = long_document()
        first, answer = generate(args, key, job)
        prior = [{"role": "user", "content": job[1]}, {"role": "assistant", "content": answer}]
        second, _ = generate(args, key, ("followup", REVERSE, 64, job[3][::-1]), prior)
        rows = [first, second]
    else:
        rows = [generate(args, key, job)[0] for job in suite()]
    data = report(rows, args.near)
    if args.out:
        with args.out.open("x", encoding="utf-8") as fp:
            json.dump(data, fp, indent=2, ensure_ascii=False, allow_nan=False)
    if data["issues"]:
        print("不纳入可比成绩。", "，".join(data["issues"]), file=sys.stderr)
        return 1
    print(data.get("summary", "近满窗首问及倒序追问通过。"))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as err:
        sys.exit(str(err))
    except (OSError, http.client.HTTPException, LookupError, ValueError, TypeError, AttributeError):
        sys.exit("运行失败。请检查本机服务、SSE 格式和输出文件路径。")
