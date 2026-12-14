"""노트 화이트보드(board.js) 계산 부분 시험 — node 로 돌린다. node 가 없으면 건너뜀."""
import os
import shutil
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
JS = r"""
const assert = require('assert');
global.window = {};
require(process.argv[1]);
const B = window.Board;
// 정리: 모르는 것·깨진 것은 버리고, 숫자는 범위 안으로
let d = B.clean({ w: 99999, items: [{ t: 'pen', p: [1.4, 2.6, 3, 4], s: 99 }, { t: 'script', x: 1 }, { t: 'text', txt: '' }, { t: 'text', txt: '가', x: 5, y: 6, c: 'red;x' }, null] });
assert.strictEqual(d.w, 4000);
assert.strictEqual(d.items.length, 2);
assert.deepStrictEqual(d.items[0].p, [1, 3, 3, 4]);
assert.strictEqual(d.items[0].s, 20);
assert.strictEqual(B.parse('{깨짐'), null);
assert.deepStrictEqual(B.parse(B.dump({})).items, []);
// 맞히기
const H = B._.hit;
assert.ok(H({ t: 'rect', x: 0, y: 0, w: 100, h: 50, s: 2 }, 100, 25, 4));
assert.ok(!H({ t: 'rect', x: 0, y: 0, w: 100, h: 50, s: 2 }, 50, 25, 4), '네모 안쪽 빈 곳은 안 맞음');
assert.ok(H({ t: 'ellipse', x: 0, y: 0, w: 100, h: 100, s: 2 }, 100, 50, 4));
assert.ok(H({ t: 'arrow', x1: 0, y1: 0, x2: 100, y2: 100, s: 2 }, 50, 52, 4));
assert.ok(H({ t: 'pen', p: [0, 0, 100, 0], s: 2 }, 50, 3, 4));
assert.ok(!H({ t: 'pen', p: [0, 0, 100, 0], s: 2 }, 50, 30, 4));
assert.ok(H({ t: 'text', x: 10, y: 10, txt: '안녕', z: 20 }, 20, 20, 2));
// 옮기기
const p = { t: 'pen', p: [0, 0, 10, 10] }; B._.move(p, 5, -5); assert.deepStrictEqual(p.p, [5, -5, 15, 5]);
const a = { t: 'arrow', x1: 0, y1: 0, x2: 1, y2: 1 }; B._.move(a, 2, 3); assert.deepStrictEqual([a.x1, a.y1, a.x2, a.y2], [2, 3, 3, 4]);
console.log('ok');
"""


def _node():
    for c in (shutil.which("node"), r"C:\nvm4w\nodejs\node.exe"):
        if c and os.path.exists(c):
            return c
    return None


class BoardTest(unittest.TestCase):
    @unittest.skipUnless(_node(), "node 가 없음")
    def test_board_js(self):
        r = subprocess.run([_node() or "node", "-e", JS, os.path.join(HERE, "board.js")], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ok", r.stdout)


if __name__ == "__main__":
    unittest.main()
