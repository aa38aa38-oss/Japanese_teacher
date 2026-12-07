"""用本機的 VOICEVOX 產生題庫發音檔（assets/voice/*.mp3）。

使用前先開啟 VOICEVOX，另外需要 node 與 ffmpeg。

    python tools/make_voice.py          只產生還沒有的音檔
    python tools/make_voice.py --force  全部重做

聲音：VOICEVOX:春日部つむぎ
"""
import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

API = "http://127.0.0.1:50021"
SPEAKER = 8  # 春日部つむぎ（ノーマル）
SPEED = 0.9
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "voice"

# 念錯或重音不對的字，在這裡指定要送給 VOICEVOX 的文字。鍵是「漢字_假名」，沒有漢字就只寫假名。
OVERRIDES = {
    "こんにちは": "こんにちは",  # 字尾要念 wa，不能改用片假名
    "こんばんは": "こんばんは",
}

DUMP = """
global.window = {};
require(process.argv[1]);
const out = [];
for (const lv of window.JT_LEVELS) for (const st of lv.stages) for (const it of st.items)
  out.push({ j: it.j || '', k: it.k, kana: !!it.r });
process.stdout.write(JSON.stringify(out));
"""


def load_items():
    raw = subprocess.run(["node", "-e", DUMP, str(ROOT / "js" / "data.js")],
                         capture_output=True, check=True).stdout
    items = {}
    for it in json.loads(raw.decode("utf-8")):
        items.setdefault(f"{it['j']}_{it['k']}" if it["j"] else it["k"], it)
    return items


def file_name(key):
    # 要和 js/game.js 的 voiceUrl() 一致
    return "-".join(f"{ord(c):x}" for c in key) + ".mp3"


def katakana(s):
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in s)


VOWELS = {v: set(row) for v, row in {
    "ア": "アカガサザタダナハバパマヤャラワァ",
    "イ": "イキギシジチヂニヒビピミリィ",
    "ウ": "ウクグスズツヅヌフブプムユュルヴゥ",
    "エ": "エケゲセゼテデネヘベペメレェ",
    "オ": "オコゴソゾトドノホボポモヨョロヲォ",
}.items()}


def sound(s):
    """把讀音化成可比較的形式：長音、を等寫法不同但發音相同的視為一樣。"""
    s = re.sub(r"[^ァ-ヶー]", "", katakana(s)).translate(str.maketrans("ヲヅヂ", "オズジ"))
    out = ""
    for c in s:
        prev = next((v for v, row in VOWELS.items() if out and out[-1] in row), "")
        if c == "ー" and prev:
            c = prev
        elif (prev, c) in (("オ", "ウ"), ("エ", "イ")):
            c = prev
        out += c
    return out


def call(path, params, body=None):
    url = f"{API}{path}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, data=body or b"", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return r.read()


def query(text):
    return json.loads(call("/audio_query", {"text": text, "speaker": SPEAKER}))


def choose(key, it):
    """決定要念的文字，回傳 (audio_query 結果, 讀音是否與題庫相符)。"""
    if key in OVERRIDES:
        return query(OVERRIDES[key]), True  # 人工指定的念法直接採用
    if it["kana"]:
        candidates = [katakana(it["k"])]  # 用片假名，避免「は」「へ」被當成助詞念成 wa、e
    elif it["j"]:
        candidates = [it["j"], it["k"], katakana(it["k"])]  # 漢字的重音較準，讀錯才改用假名
    else:
        candidates = [it["k"], katakana(it["k"])]
    for text in candidates:
        q = query(text)
        if sound(q["kana"]) == sound(it["k"]):
            return q, True
    return query(candidates[0] if not it["j"] else it["k"]), False


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    force = "--force" in sys.argv
    items = load_items()
    OUT.mkdir(parents=True, exist_ok=True)
    wanted = {file_name(k) for k in items}
    for old in OUT.glob("*.mp3"):
        if old.name not in wanted:
            old.unlink()
    made, mismatches = 0, []
    for n, (key, it) in enumerate(items.items(), 1):
        path = OUT / file_name(key)
        if path.exists() and not force and key not in OVERRIDES:
            continue
        q, ok = choose(key, it)
        if not ok:
            mismatches.append(f"{key} → {q['kana']}")
        q["speedScale"] = SPEED
        wav = call("/synthesis", {"speaker": SPEAKER}, json.dumps(q).encode())
        tmp = path.with_suffix(".tmp")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", "pipe:0",
                        "-ac", "1", "-b:a", "64k", "-f", "mp3", str(tmp)], input=wav, check=True)
        tmp.replace(path)
        made += 1
        if n % 100 == 0:
            print(f"{n}/{len(items)}", flush=True)
    size = sum(p.stat().st_size for p in OUT.glob("*.mp3"))
    print(f"共 {len(items)} 個詞，本次產生 {made} 個，資料夾 {size / 1e6:.1f} MB")
    print(f"讀音與題庫寫法不同、需要人工確認：{len(mismatches)} 個")
    for m in mismatches:
        print("  " + m)


if __name__ == "__main__":
    main()
