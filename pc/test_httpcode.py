"""작업대 요청 ↔ 코드(httpcode.js) 시험 — node 로 돌린다. node 가 없으면 건너뜀."""
import os
import shutil
import subprocess
import tempfile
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
// 파일 올리기 — .http 의 multipart 를 코드로
const CT = 'multipart/form-data; boundary=XX', cd = 'Content-Disposition: form-data; name=';
const form = H.formOf([{ text: `--XX\n${cd}"t"\n\n상품; "하나"\n--XX\n${cd}"img[]"; filename="b.png"\nContent-Type: image/png\n\n` }, { file: './a b.png' }, { text: `\n--XX\n${cd}"img[]"; filename="c.png"\n\n` }, { file: 'C:/x/c.png' }, { text: `\n--XX\n${cd}"j"\nContent-Type: application/json\n\n{"a":1}\n--XX--` }], CT);
assert.deepStrictEqual(form.map(f => [f.name, f.text, f.file, f.filename, f.type]), [['t', '상품; "하나"', undefined, '', ''], ['img[]', undefined, './a b.png', 'b.png', 'image/png'], ['img[]', undefined, 'C:/x/c.png', 'c.png', ''], ['j', '{"a":1}', undefined, '', 'application/json']]);
assert.strictEqual(H.formOf([{ text: 'x' }], 'text/plain'), null); assert.strictEqual(H.formOf([{ text: '그냥 글' }], CT), null);
const up = { method: 'POST', url: 'https://a.test/up', headers: [['Content-Type', CT], ['X-A', '1'], ['X-A', '2']], body: '', form };
const uc = H.toPhpCurl(up), ug = H.toGuzzle(up), us = H.toCurl(up);
for (const s of [uc, ug, us]) assert.ok(!s.includes('boundary'), '경계는 보내는 쪽이 정한다');
assert.ok(uc.includes("'img[0]' => new CURLFile(__DIR__ . '/a b.png', 'image/png', 'b.png'),") && uc.includes("'img[1]' => new CURLFile('C:/x/c.png',"));
assert.ok(uc.includes("'X-A: 1'") && uc.includes("'X-A: 2'"));
assert.ok(ug.includes("['name' => 'img[]', 'contents' => fopen(__DIR__ . '/a b.png', 'rb'), 'filename' => 'b.png', 'headers' => ['Content-Type' => 'image/png']],"));
assert.ok(ug.includes("'X-A' => ['1', '2'],"));
assert.ok(us.includes(`-F 'img[]=@./a b.png;type=image/png;filename=b.png'`) && us.includes(`--form-string 't=상품; "하나"'`) && us.includes(`-F 'j="{\\"a\\":1}";type=application/json'`), us);
const ub = H.fromCurl(us); assert.ok(ub.body.includes(`${cd}"t"\n\n상품; "하나"\n`) && ub.body.includes(`${cd}"j"\nContent-Type: application/json\n\n{"a":1}\n`), ub.body);
const bin = { method: 'PUT', url: 'https://a.test/b', headers: [['Content-Type', 'image/png']], body: '', file: './a.png' };
assert.ok(H.toPhpCurl(bin).includes("CURLOPT_POSTFIELDS => file_get_contents(__DIR__ . '/a.png'),")); assert.ok(H.toGuzzle(bin).includes("'body' => fopen(__DIR__ . '/a.png', 'rb'),")); assert.ok(H.toCurl(bin).includes("--data-binary '@./a.png'"));
assert.strictEqual(H.fromCurl(H.toCurl(bin)).body, '< ./a.png');
require('fs').writeFileSync(process.argv[2] + '.c.php', '<?php\n' + uc); require('fs').writeFileSync(process.argv[2] + '.g.php', '<?php\n' + ug);
// JSON → PHP 클래스
const J = { order_no: 'A1', total: 1200, buyer: { name: '김', phone: null }, items: [{ sku: 'x', qty: 1 }, { sku: 'y', qty: 2, option: 'red' }], tags: ['a'], 'class': 'x', '2nd': 1 };
const p8 = H.jsonToPhp(J, { name: 'order', ns: 'App\\Dto' });
assert.ok(p8.includes('final class Order\n'));
assert.ok(p8.includes('final class OrderItem\n'), '흔한 이름은 부모 이름을 붙인다');
assert.ok(p8.includes('public readonly ?string $option = null,'));
assert.ok(p8.indexOf('$option = null') > p8.indexOf('readonly int $qty'), '기본값 있는 인자는 뒤로');
assert.ok(p8.includes("orderNo: $data['order_no'],"));
assert.ok(p8.includes("items: array_map([OrderItem::class, 'fromArray'], $data['items'] ?? []),"));
assert.ok(p8.includes('/** @var string[] */'));
assert.ok(p8.includes('$f2nd'));
assert.ok(p8.indexOf('class OrderBuyer') < 0 && p8.indexOf('class Buyer') < p8.indexOf('class Order\n'), '안쪽 클래스가 먼저');
const p7 = H.jsonToPhp([{ id: 1 }, { id: 2.5, name: 'n' }], { name: 'products', php: 7 });
assert.ok(p7.includes('class Product\n') && !p7.includes('readonly') && !p7.includes('strict_types'));
assert.ok(p7.includes('public float $id;'));
assert.ok(p7.includes("$o->name = $data['name'] ?? null;"));
assert.throws(() => H.jsonToPhp(3));
assert.strictEqual(H._.single('categories'), 'category'); assert.strictEqual(H._.single('status'), 'status'); assert.strictEqual(H._.single('boxes'), 'box');
require('fs').writeFileSync(process.argv[2], p8); require('fs').writeFileSync(process.argv[3], p7);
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
        tmp = tempfile.mkdtemp(prefix="hcode-")
        try:
            a, b = os.path.join(tmp, "p8.php"), os.path.join(tmp, "p7.php")
            r = subprocess.run([_node() or "node", "-e", JS, os.path.join(HERE, "httpcode.js"), a, b], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("ok", r.stdout)
            php = shutil.which("php")
            if php:                                           # 만든 PHP 가 문법에 맞나(이 PC 의 php 로)
                for f in (a, b, a + ".c.php", a + ".g.php"):
                    lint = subprocess.run([php, "-l", f], capture_output=True, text=True, errors="replace", timeout=60)
                    self.assertEqual(lint.returncode, 0, lint.stdout + lint.stderr)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
