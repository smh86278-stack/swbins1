"""작업대 요청 ↔ 코드(httpcode.js) 시험 — node 로 돌린다. node 가 없으면 건너뜀."""
import os
import shutil
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
JS = r"""
const assert = require('assert');
require(process.argv[1]);
const H = globalThis.HttpCode;
// bash — 크롬 「Copy as cURL (bash)」 모양
let r = H.fromCurl(`curl 'https://api.example.com/v2/orders?mall=a' \
  -H 'authorization: Bearer abc' \
  -H 'content-type: application/json' \
  --data-raw $'{"name":"it\\'s","memo":"한글\\\\n둘"}' \
  --compressed`);
assert.strictEqual(r.method, 'POST');
assert.strictEqual(r.url, 'https://api.example.com/v2/orders?mall=a');
assert.deepStrictEqual(r.headers[0], ['authorization', 'Bearer abc']);
assert.strictEqual(JSON.parse(r.body).name, "it's");
assert.strictEqual(JSON.parse(r.body).memo, '한글\n둘');
// cmd — 크롬 「Copy as cURL (cmd)」 모양
r = H.fromCurl('curl "https://x.test/a" ^\n  -H "accept: */*" ^\n  --data-raw "^{^\\^"a^\\^":1^}"');
assert.strictEqual(r.url, 'https://x.test/a');
assert.deepStrictEqual(r.headers[0], ['accept', '*/*']);
assert.strictEqual(r.body, '{"a":1}');
r = H.fromCurl('curl ^"https://x.test/a?b=1^&c=2^" ^\n  --data-raw ^"^{^\\^"a^\\^":^\\^"가 나^\\^"^}^"');   // 크롬 cmd 진짜 모양
assert.strictEqual(r.url, 'https://x.test/a?b=1&c=2'); assert.strictEqual(r.body, '{"a":"가 나"}');
// 짧은 옵션 붙여 쓰기 · -u · -G · --data-urlencode
r = H.fromCurl("curl -XPUT -u id:pw example.com/x -G -d a=1 --data-urlencode 'q=가 b'");
assert.strictEqual(r.method, 'PUT');
assert.strictEqual(r.url, 'http://example.com/x?a=1&q=%EA%B0%80+b');
assert.strictEqual(r.headers[0][1], 'Basic ' + Buffer.from('id:pw').toString('base64'));
assert.strictEqual(r.body, '');
// form-urlencoded 기본 · 기본 메서드 · --json
r = H.fromCurl('curl https://a.test -d x=1 -d y=2');
assert.strictEqual(r.method, 'POST'); assert.strictEqual(r.body, 'x=1&y=2');
assert.ok(r.headers.some(h => h[1] === 'application/x-www-form-urlencoded'));
r = H.fromCurl(`curl --json '{"k":[1,2]}' https://a.test`);
assert.ok(r.headers.some(h => h[0] === 'Accept'));
// -F 파일 · 쿠키 파일 → 알림
r = H.fromCurl('curl -F name=kim -F file=@/tmp/a.png -b cookies.txt https://a.test/up');
assert.ok(/multipart\/form-data/.test(r.headers.find(h => h[0] === 'Content-Type')[1]));
assert.ok(r.body.includes('< /tmp/a.png'));
assert.strictEqual(r.notes.length, 2);
assert.throws(() => H.fromCurl('wget https://a'));
assert.throws(() => H.fromCurl('curl -s'));
// 만들기
const req = { method: 'POST', url: "https://a.test/o?x=it's", headers: [['Content-Type', 'application/json'], ['X-Key', 'k']], body: '{"a":1,"b":[true,null,"한"],"c":{}}' };
const php = H.toPhpCurl(req);
assert.ok(php.includes("CURLOPT_URL => 'https://a.test/o?x=it\\'s',"));
assert.ok(php.includes('CURLOPT_POST => true,'));
assert.ok(php.includes("json_encode([\n        'a' => 1,"));
assert.ok(php.includes("'한',"));
assert.ok(php.includes('$data = json_decode($response, true);'));
const gz = H.toGuzzle(req);
assert.ok(gz.includes("'json' => ["));
assert.ok(!gz.includes("'Content-Type'"), 'json 이면 Content-Type 은 Guzzle 이 붙인다');
assert.ok(gz.includes("'X-Key' => 'k',"));
assert.ok(H.toGuzzle({ method: 'POST', url: 'u', headers: [['Content-Type', 'application/x-www-form-urlencoded']], body: 'a=1&b=%EA%B0%80' }).includes("'b' => '가',"));
assert.ok(H.toPhpCurl({ method: 'DELETE', url: 'u', headers: [], body: '' }).includes("CURLOPT_CUSTOMREQUEST => 'DELETE'"));
const sh = H.toCurl({ method: 'PATCH', url: 'https://a', headers: [['A', "it's"]], body: 'x' });
assert.strictEqual(sh, "curl \\\n  -X PATCH \\\n  'https://a' \\\n  -H 'A: it'\\''s' \\\n  --data-raw 'x'\n");
// 왕복: 만든 curl 을 다시 읽으면 같다
const back = H.fromCurl(H.toCurl(req));
assert.deepStrictEqual([back.method, back.url, back.body], [req.method, req.url, req.body]);
assert.strictEqual(H.toHttp(req, '주문'), "### 주문\nPOST https://a.test/o?x=it's\nContent-Type: application/json\nX-Key: k\n\n" + req.body + '\n');
console.log('ok');
"""


def _node():
    for c in (shutil.which("node"), r"C:\nvm4w\nodejs\node.exe"):
        if c and os.path.exists(c):
            return c
    return None


class HttpCodeTest(unittest.TestCase):
    @unittest.skipUnless(_node(), "node 가 없음")
    def test_httpcode_js(self):
        r = subprocess.run([_node() or "node", "-e", JS, os.path.join(HERE, "httpcode.js")], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ok", r.stdout)


if __name__ == "__main__":
    unittest.main()
