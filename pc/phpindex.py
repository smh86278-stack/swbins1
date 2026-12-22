"""작업대 PHP 색인 (12-15 「PHP 깊이」) — 클래스·메서드·속성·상수·함수가 어디 있고 누가 누구를 잇는지, 이름이 어디서 쓰이는지.

이 PC 의 php 내장 토크나이저(token_get_all)로 글만 읽는다 — 프로젝트 코드를 돌리지 않는다(-n: php.ini·확장도 안 읽음).
무료 언어 서버에 없는 구현·재정의로 가기 · 클래스 계층 · 이름 바꾸기 · 호출 계층 · 고치기가 이 색인을 쓴다.
식의 타입은 변수의 흐름·갈래·적힌 타입·문서 타입(제네릭)까지 따라간다(푸는 것은 phptype.py). 모르는 자리는 「ask」 로 돌려주고 화면이 언어 서버의 「정의」 답으로 가린다.
"""
import base64
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time

import ide
import phptype

NOWIN = 0x08000000 if os.name == "nt" else 0
EXT = (".php", ".inc", ".phtml", ".php5", ".module")
SKIP = {".git", "node_modules", ".idea", ".vs", ".svn", "__pycache__"}
MAXB, MAXF = 1024 * 1024, 60000
VER = 10
BUILTIN = "<php>"

# ---------------------------------------------------------------- php 쪽 — 파일 하나를 읽어 JSON 한 줄
SCRIPT = r'''<?php
error_reporting(0); ini_set('memory_limit', '1G');
function toks($s) {
    $o = []; $line = 1; $ls = 0; $p = 0;
    foreach (token_get_all($s) as $t) {
        $a = is_array($t); $x = $a ? $t[1] : $t;
        $o[] = [$a ? $t[0] : $x, $x, $line, $p - $ls, $p];
        $n = substr_count($x, "\n"); $p += strlen($x);
        if ($n) { $line += $n; $ls = $p - strlen($x) + strrpos($x, "\n") + 1; }
    }
    return $o;
}
const WS = [T_WHITESPACE => 1, T_COMMENT => 1, T_DOC_COMMENT => 1];
const NM = [T_STRING => 1, T_NAME_QUALIFIED => 1, T_NAME_FULLY_QUALIFIED => 1, T_NAME_RELATIVE => 1];
const PRIM = ['self'=>1,'static'=>1,'parent'=>1,'array'=>1,'string'=>1,'int'=>1,'float'=>1,'bool'=>1,'false'=>1,'true'=>1,'null'=>1,'void'=>1,'never'=>1,'mixed'=>1,'object'=>1,'iterable'=>1,'callable'=>1];
function res($n, $ns, $use) {
    if ($n === '') return '';
    if ($n[0] === '\\') return substr($n, 1);
    if (stripos($n, 'namespace\\') === 0) return ($ns ? $ns . '\\' : '') . substr($n, 10);
    $k = strpos($n, '\\'); $h = strtolower($k === false ? $n : substr($n, 0, $k));
    if ($k === false && isset(PRIM[$h])) return $h;
    if (isset($use[$h])) return $use[$h] . ($k === false ? '' : substr($n, $k));
    return ($ns ? $ns . '\\' : '') . $n;
}
function cutw($x, $p, $off, $w, $pre) {                          // 낱말 중간이면 true
    $a = $p ? $x[$p - 1] : ' '; $b = $x[$off] ?? ' ';
    return preg_match($pre, $a) || preg_match('/\w/', $b) || (ord($w[0]) > 127 && ord($a) > 127) || (ord($w[strlen($w) - 1]) > 127 && ord($b) > 127);
}
class P {
    public $S = [], $n, $ns = '', $use = [], $uf = [], $uc = [], $uses = [], $cls = [], $fns = [], $cons = [], $names = [], $docs = [], $fun = [];
    function __construct($src) {
        foreach (toks($src) as $t) {
            if ($t[0] === T_DOC_COMMENT || $t[0] === T_COMMENT) $this->words($t[1]);
            if ($t[0] === T_DOC_COMMENT) { $doc = $t; continue; }
            if (isset(WS[$t[0]])) continue;
            if (!empty($doc)) { $this->docs[count($this->S)] = $doc; $doc = null; }
            if ($t[0] === T_ENCAPSED_AND_WHITESPACE && strlen($t[1]) === 1 && strpos('(){}[];,:=?&', $t[1]) !== false) $t[1] = ' ';   // "{{$x}" 의 글자 하나가 진짜 괄호로 세이지 않게
            $this->S[] = $t;
        }
        $this->n = count($this->S);
    }
    function words($x) { if (preg_match_all('/[A-Za-z_]\w*|[\w\x80-\xff]*[\x80-\xff][\w\x80-\xff]*/', $x, $m)) foreach ($m[0] as $w) $this->names[strtolower($w)] = 1; if (preg_match_all('/[\x80-\xff]+/', $x, $m)) foreach ($m[0] as $w) $this->names[$w] = 1; }
    function r($n) { return res($n, $this->ns, $this->use); }
    function type(&$i) {                                        // 타입 글 — 이름은 네임스페이스까지 풀어서
        $o = '';
        for (; $i < $this->n; $i++) {
            $t = $this->S[$i];
            if (isset(NM[$t[0]])) $o .= isset(PRIM[strtolower($t[1])]) ? strtolower($t[1]) : '\\' . $this->r($t[1]);
            elseif ($t[0] === T_ARRAY || $t[0] === T_CALLABLE || $t[0] === T_STATIC) $o .= strtolower($t[1]);
            elseif (in_array($t[1], ['?', '|', '(', ')'], true)) { if ($t[1] === ')' && substr_count($o, '(') <= substr_count($o, ')')) break; $o .= $t[1]; }
            elseif ($t[1] === '&' && isset($this->S[$i + 1]) && $this->S[$i + 1][0] !== T_VARIABLE && $this->S[$i + 1][0] !== T_ELLIPSIS && $this->S[$i + 1][1] !== '&') $o .= '&';
            else break;
        }
        return $o;
    }
    function skip($i, $a, $b) { $d = 0; for (; $i < $this->n; $i++) { $x = $this->S[$i][1]; if ($x === $a || ($a === '{' && ($this->S[$i][0] === T_CURLY_OPEN || $this->S[$i][0] === T_DOLLAR_OPEN_CURLY_BRACES))) $d++; elseif ($x === $b && --$d === 0) return $i; } return $this->n - 1; }
    function params($i) {                                       // $i = '(' → [[타입, 이름, 기본값 글|null, &, ..., 승격 가시성, 줄, 칸], …], ')' 자리
        $e = $this->skip($i, '(', ')'); $o = []; $i++;
        while ($i < $e) {
            $vis = ''; $ro = false;
            while ($i < $e) {
                $t = $this->S[$i];
                if ($t[0] === T_ATTRIBUTE) { $i = $this->skipAttr($i) + 1; continue; }
                if (in_array($t[0], [T_PUBLIC, T_PROTECTED, T_PRIVATE], true)) { $vis = strtolower($t[1]); $i++; continue; }
                if ($t[0] === T_READONLY) { $ro = true; $i++; continue; }
                break;
            }
            $ty = $this->type($i); $ref = $var = false;
            if ($i < $e && $this->S[$i][1] === '&') { $ref = true; $i++; }
            if ($i < $e && $this->S[$i][0] === T_ELLIPSIS) { $var = true; $i++; }
            if ($i >= $e || $this->S[$i][0] !== T_VARIABLE) { $i++; continue; }
            $v = $this->S[$i]; $i++; $def = null;
            if ($i < $e && $this->S[$i][1] === '=') { $def = ''; $i++; $d = 0; for (; $i < $e; $i++) { $x = $this->S[$i][1]; if ($x === '(' || $x === '[') $d++; if ($x === ')' || $x === ']') $d--; if ($x === ',' && $d === 0) break; $def .= $x; } }
            $o[] = [$ty, substr($v[1], 1), $def, $ref, $var, $vis ?: ($ro ? 'public' : ''), $v[2], $v[3]];
            while ($i < $e && $this->S[$i][1] !== ',') { if ($this->S[$i][1] === '{') $i = $this->skip($i, '{', '}'); $i++; }
            $i++;
        }
        return [$o, $e];
    }
    function skipAttr($i) { $d = 0; for (; $i < $this->n; $i++) { $x = $this->S[$i]; if ($x[0] === T_ATTRIBUTE || $x[1] === '[') $d++; elseif ($x[1] === ']' && --$d === 0) return $i; } return $this->n - 1; }
    function useStmt($i) {                                      // 맨 바깥 use … ;
        $kind = 'c'; $j = $i + 1;
        if ($this->S[$j][0] === T_FUNCTION) { $kind = 'f'; $j++; } elseif ($this->S[$j][0] === T_CONST) { $kind = 'k'; $j++; }
        $pre = ''; $cur = null; $al = null; $k0 = $kind; $in = false;
        $add = function () use (&$cur, &$al, &$kind, &$pre, $i) {
            if (!$cur) return; $f = ltrim($pre . $cur[1], '\\'); $q = strrpos($f, '\\'); $a = $al ?: ($q === false ? $f : substr($f, $q + 1));
            if ($kind === 'c') $this->use[strtolower($a)] = $f; elseif ($kind === 'f') $this->uf[strtolower($a)] = $f; else $this->uc[$a] = $f;
            $this->uses[] = [$kind, $f, $a, $cur[2], $cur[3], $this->S[$i][2], $al ? 1 : 0]; $cur = $al = null;
        };
        for (; $j < $this->n; $j++) {
            $t = $this->S[$j];
            if ($t[1] === ';') { $add(); break; }
            if ($t[1] === ',') { $add(); if ($in) $kind = $k0; continue; }
            if ($t[1] === '{') { $pre = $cur ? rtrim($cur[1], '\\') . '\\' : $pre; $cur = null; $in = true; continue; }
            if ($t[1] === '}') { $add(); continue; }
            if ($t[0] === T_FUNCTION) { $kind = 'f'; continue; } if ($t[0] === T_CONST) { $kind = 'k'; continue; }
            if ($t[0] === T_AS) { $al = $this->S[++$j][1]; continue; }
            if (isset(NM[$t[0]])) $cur = $t;
        }
        return $j;
    }
    function run() {
        $S = $this->S; $n = $this->n; $st = []; $pend = null; $pe = -1; $mods = [];
        $cc = function () use (&$st) { for ($k = count($st) - 1; $k >= 0; $k--) { if ($st[$k] && $st[$k][0] === 'c') return [$st[$k][1], $k === count($st) - 1]; if ($st[$k] && $st[$k][0] === 'f') return [$st[$k][2], false]; } return [null, false]; };
        for ($i = 0; $i < $n; $i++) {
            $t = $S[$i]; $k = $t[0]; $x = $t[1]; $pv = $i ? $S[$i - 1] : [0, ''];
            if (isset(NM[$k])) { foreach (explode('\\', strtolower($x)) as $w) $this->names[$w] = 1; }
            elseif ($k === T_VARIABLE) $this->names[strtolower(substr($x, 1))] = 1;
            elseif ($k === T_CONSTANT_ENCAPSED_STRING && strlen($x) < 200) $this->words($x);
            elseif ($k === T_ENCAPSED_AND_WHITESPACE) $this->words($x);
            if ($k === T_ATTRIBUTE) { continue; }
            if ($k === T_NAMESPACE && isset($S[$i + 1]) && (isset(NM[$S[$i + 1][0]]) || $S[$i + 1][1] === '{')) {
                $this->ns = isset(NM[$S[$i + 1][0]]) ? $S[$i + 1][1] : ''; $this->use = $this->uf = $this->uc = []; $mods = []; continue;
            }
            [$c, $direct] = $cc();
            if ($k === T_USE && $c === null && !($st && array_filter($st, fn($z) => $z && $z[0] === 'f')) && $pv[1] !== ')') {
                $u = $i; $i = $this->useStmt($i); for (; $u < $i; $u++) if (isset(NM[$S[$u][0]])) foreach (explode('\\', strtolower($S[$u][1])) as $w) $this->names[$w] = 1; continue;
            }
            if (in_array($k, [T_CLASS, T_INTERFACE, T_TRAIT, T_ENUM], true) && $pv[0] !== T_DOUBLE_COLON && $pv[0] !== T_OBJECT_OPERATOR) {
                $nm = $S[$i + 1] ?? null; $anon = !$nm || $nm[0] !== T_STRING || in_array(strtolower($nm[1]), ['extends', 'implements'], true) && $pv[0] === T_NEW;
                $rec = ['n' => $anon ? '' : ($this->ns ? $this->ns . '\\' : '') . $nm[1], 'k' => [T_CLASS => 'class', T_INTERFACE => 'interface', T_TRAIT => 'trait', T_ENUM => 'enum'][$k], 'l' => $anon ? $t[2] : $nm[2], 'c' => $anon ? $t[3] : $nm[3], 'x' => [], 'i' => [], 't' => [], 'm' => [], 'p' => [], 'q' => [], 'a' => isset($mods[T_ABSTRACT]) ? 1 : 0, 'f' => isset($mods[T_FINAL]) ? 1 : 0, 'e' => 0, 'b' => 0];
                $d = $this->docAt($i); if ($d) { $d = $this->dt($d[1]); foreach (['tp', 'gx', 'mx', 'dm', 'dq', 'se'] as $w) if ($d[$w]) $rec[$w] = $d[$w]; }
                $j = $i + ($anon ? 1 : 2); if ($anon && ($S[$j][1] ?? '') === '(') { /* new class(...) 의 인자 — 그 안도 훑어야 하므로 이름만 앞서 본다 */ $j = $this->skip($j, '(', ')') + 1; }
                $w = '';
                for (; $j < $n && $S[$j][1] !== '{' && $S[$j][1] !== ';'; $j++) {
                    if ($S[$j][0] === T_EXTENDS) $w = 'x'; elseif ($S[$j][0] === T_IMPLEMENTS) $w = 'i'; elseif ($w && isset(NM[$S[$j][0]])) $rec[$w][] = $this->r($S[$j][1]);
                }
                if ($rec['k'] === 'enum') { $rec['i'][] = 'UnitEnum'; for ($z = $i; $z < $j; $z++) if ($S[$z][1] === ':') { $rec['i'][] = 'BackedEnum'; break; } }
                $rec['b'] = $S[$j][2] ?? 0; $this->cls[] = $rec; $pend = ['c', count($this->cls) - 1, $j]; $mods = []; continue;
            }
            if (in_array($k, [T_PUBLIC, T_PROTECTED, T_PRIVATE, T_STATIC, T_ABSTRACT, T_FINAL, T_READONLY, T_VAR], true)) { if ($i > $pe) $mods[$k] = $i; continue; }
            if ($k === T_FUNCTION || $k === T_FN) {
                $j = $i + 1; $rf = isset($S[$j]) && $S[$j][1] === '&'; if ($rf) $j++;
                $nm = $k === T_FUNCTION && isset($S[$j]) && $S[$j][1] !== '(' ? $S[$j] : null;
                $pj = $j; while ($pj < $n && $S[$pj][1] !== '(') $pj++;
                [$ps, $e] = $this->params($pj); $pe = max($pe, $e); $z = $e + 1; $rt = '';
                if (isset($S[$z]) && $S[$z][0] === T_USE) { $z = $this->skip($z + 1, '(', ')') + 1; }
                if (isset($S[$z]) && $S[$z][1] === ':') { $z++; $rt = $this->type($z); }
                if ($nm) {
                    $this->names[strtolower($nm[1])] = 1;
                    $hd = $mods ? min($mods) : $i; $dd = $this->docAt($i); $dd = $dd ? $this->dt($dd[1]) : null; $dr = $dd['return'] ?? ''; $dp = $dd['param'] ?? [];
                    $m = ['n' => $nm[1], 'l' => $nm[2], 'c' => $nm[3], 's' => isset($mods[T_STATIC]) ? 1 : 0, 'v' => isset($mods[T_PRIVATE]) ? 'private' : (isset($mods[T_PROTECTED]) ? 'protected' : 'public'), 'a' => isset($mods[T_ABSTRACT]) || (isset($S[$z]) && $S[$z][1] === ';') ? 1 : 0, 'f' => isset($mods[T_FINAL]) ? 1 : 0, 'g' => $ps, 'r' => $rt, 'h' => $S[$hd][2], 'e' => $nm[2]];
                    if ($dr) $m['dr'] = $dr; if ($dp) $m['dp'] = $dp; if (!empty($dd['tp'])) $m['tp'] = $dd['tp']; if ($rf) $m['rf'] = 1;
                    if ($c !== null && $direct) { $this->cls[$c]['m'][] = $m; $ix = ['m', $c, count($this->cls[$c]['m']) - 1]; foreach ($ps as $q) if ($q[5]) $this->cls[$c]['p'][] = ['n' => $q[1], 'l' => $q[6], 'c' => $q[7], 'v' => $q[5], 's' => 0, 't' => $q[0], 'o' => 1]; }
                    else { $m['n'] = ($this->ns ? $this->ns . '\\' : '') . $nm[1]; $this->fns[] = $m; $ix = ['f', count($this->fns) - 1]; }
                } else $ix = null;
                if (isset($S[$z]) && $S[$z][1] === '{') $pend = ['f', $ix, $c !== null && $direct ? $c : $c, $z]; elseif ($ix && isset($S[$z]) && $S[$z][1] === ';') $this->endOf($ix, $S[$z][2]);
                $mods = []; continue;
            }
            if ($c !== null && $direct && $i > $pe) {           // 메서드 인자 칸($pe 까지)은 속성이 아니다
                if ($k === T_USE) { $j = $i + 1; for (; $j < $n && $S[$j][1] !== ';' && $S[$j][1] !== '{'; $j++) if (isset(NM[$S[$j][0]])) { $this->cls[$c]['t'][] = $this->r($S[$j][1]); foreach (explode('\\', strtolower($S[$j][1])) as $w) $this->names[$w] = 1; } $i = $S[$j][1] === '{' ? $this->skip($j, '{', '}') : $j; $mods = []; continue; }
                if ($k === T_CONST || $k === T_CASE) {
                    $j = $i + 1; if ($k === T_CONST) while (isset($S[$j + 1]) && $S[$j + 1][1] !== '=' && $S[$j][1] !== ';') $j++;
                    while ($j < $n) { $this->names[strtolower($S[$j][1])] = 1; $this->cls[$c]['q'][] = ['n' => $S[$j][1], 'l' => $S[$j][2], 'c' => $S[$j][3], 'v' => isset($mods[T_PRIVATE]) ? 'private' : (isset($mods[T_PROTECTED]) ? 'protected' : 'public'), 'o' => $k === T_CASE ? 1 : 0]; $d = 0; for (; $j < $n; $j++) { $y = $S[$j][1]; if ($y === '(' || $y === '[') $d++; if ($y === ')' || $y === ']') $d--; if ($d === 0 && ($y === ',' || $y === ';')) break; } if (($S[$j][1] ?? ';') === ';') break; $j++; }
                    $mods = []; continue;
                }
                if ($mods && !isset($mods['t']) && (isset(NM[$k]) || $x === '?' || $x === '(' || $k === T_ARRAY)) { $z = $i; $mods['t'] = $this->type($z); if ($z > $i) { for ($q = $i; $q < $z; $q++) if (isset(NM[$S[$q][0]])) foreach (explode('\\', strtolower($S[$q][1])) as $w) $this->names[$w] = 1; $i = $z - 1; } continue; }
                if ($k === T_VARIABLE && ($mods || $pv[1] === ',')) {
                    if ($mods) $pm = $mods; $hd = min(array_filter($pm, 'is_int')); $dd = $this->docAt($hd); $dd = $dd ? $this->dt($dd[1])['var'][0][0] ?? '' : ''; $ty = $pm['t'] ?? '';
                    $nt = $ty; if (!$ty) $ty = $dd;
                    $this->cls[$c]['p'][] = ['n' => substr($x, 1), 'l' => $t[2], 'c' => $t[3], 'v' => isset($pm[T_PRIVATE]) ? 'private' : (isset($pm[T_PROTECTED]) ? 'protected' : 'public'), 's' => isset($pm[T_STATIC]) ? 1 : 0, 't' => $ty, 'o' => 0, 'ro' => isset($pm[T_READONLY]) ? 1 : 0] + ($nt && $dd ? ['dt' => $dd] : []); $mods = [];
                    for ($d = 0, $j = $i + 1; $j < $n; $j++) { $y = $S[$j][1]; if ($y === '(' || $y === '[') $d++; if ($y === ')' || $y === ']') $d--; if ($y === '{') { $j = $this->skip($j, '{', '}'); break; } if ($d === 0 && ($y === ',' || $y === ';')) { if ($y === ',') $j--; break; } if (isset(NM[$S[$j][0]])) foreach (explode('\\', strtolower($y)) as $w) $this->names[$w] = 1; }
                    $i = $j; continue;
                }
            }
            if ($c !== null && $k === T_OBJECT_OPERATOR && $pv[1] === '$this' && ($S[$i + 2][1] ?? '') === '=' && count($this->cls[$c]['pt'][$S[$i + 1][1]] ?? []) < 4) {   // $this->x = new X · = $인자 — 타입을 안 적은 속성에 쓴다
                $z = $S[$i + 3] ?? [0, '']; $ty = '';
                if ($z[0] === T_NEW && isset(NM[$S[$i + 4][0] ?? 0])) $ty = $this->nty($S[$i + 4][1]);
                elseif ($z[0] === T_VARIABLE && ($S[$i + 4][1] ?? '') === ';' && ($m = $this->fnOf($st))) foreach ($m['g'] as $q) if ('$' . $q[1] === $z[1]) $ty = $m['dp'][$q[1]] ?? $q[0];
                if ($ty && !in_array($ty, $this->cls[$c]['pt'][$S[$i + 1][1]] ?? [], true)) $this->cls[$c]['pt'][$S[$i + 1][1]][] = $ty;
            }
            if ($k === T_RETURN && ($S[$i + 1][1] ?? ';') !== ';' && ($m = $this->fnOf($st)) && !$m['r'] && empty($m['dr'])) $this->need[$m['l'] . ':' . $m['c']] = 1;   // 돌려주는 타입을 안 적은 함수 — rets() 가 return 식을 읽는다
            if ($c === null && $k === T_CONST) { $this->cons[] = ['n' => ($this->ns ? $this->ns . '\\' : '') . $S[$i + 1][1], 'l' => $S[$i + 1][2], 'c' => $S[$i + 1][3]]; }
            if ($x === '{' || $k === T_CURLY_OPEN || $k === T_DOLLAR_OPEN_CURLY_BRACES) { if ($pend && ($pend[0] === 'c' ? $pend[2] : $pend[3]) === $i) { $st[] = $pend; $pend = null; } else $st[] = null; $mods = []; }
            elseif ($x === '}') { $q = array_pop($st); if ($q && $q[0] === 'c') $this->cls[$q[1]]['e'] = $t[2]; elseif ($q && $q[0] === 'f' && $q[1]) $this->endOf($q[1], $t[2]); $mods = []; }
            elseif ($x === ';') $mods = [];
        }
        $o = ['ns' => $this->ns, 'cls' => $this->cls, 'fns' => $this->fns, 'names' => ' ' . implode(' ', array_map('strval', array_keys($this->names))) . ' '];
        if ($this->cons) $o['cons'] = $this->cons;
        return $o;
    }
    const DPR = ['list'=>1,'integer'=>1,'boolean'=>1,'double'=>1,'scalar'=>1,'resource'=>1,'numeric'=>1,'is'=>1,'not'=>1,'of'=>1];
    function docType($s) {                                      // 문서 타입의 이름들을 네임스페이스까지 풀어서
        $o = ''; foreach (preg_split('/([|&?()\[\]<>,{}:=\s])/', $s, -1, PREG_SPLIT_DELIM_CAPTURE) as $w) {
            if (!preg_match('/^\\\\?[A-Za-z_\x80-\xff][\w\\\\\x80-\xff]*$/', $w)) { $o .= $w === '$this' ? 'static' : (trim($w) === '' && $w !== '' ? ' ' : $w); continue; }
            if (isset(PRIM[strtolower($w)])) $o .= strtolower($w); elseif (isset(self::DPR[$w])) $o .= $w; else { $n = $this->r($w); $o .= $this->tb && isset($this->tb[strtolower($n)]) ? $this->tb[strtolower($n)] : '\\' . $n; }
        } return $o; }
    function tpl($tp) { $o = []; foreach ($tp as [$n, $b]) $o[strtolower(ltrim($n, '\\'))] = $b === '' ? 'mixed' : (strpbrk($b, '|&') ? "($b)" : $b); return $o; }
    static function cutT($s) {                                  // 글 맨 앞의 타입 하나 — 괄호 안의 빈칸은 넘는다
        $d = 0; $n = strlen($s); $l = '';
        for ($p = 0; $p < $n; $p++) { $c = $s[$p];
            if (strpos('<({[', $c) !== false) $d++; elseif (strpos('>)}]', $c) !== false) { if (--$d < 0) break; }
            elseif ($d === 0 && ctype_space($c)) { if ($c === "\n") break; $r = ltrim(substr($s, $p, 80)); if ($r !== '' && ($r[0] === '|' || $r[0] === '&' && !preg_match('/^&\s*[$.&]/', $r)) || $l === '|' || $l === '&' || $l === ':') continue; break; }
            if (!ctype_space($c)) $l = $c; }
        return substr($s, 0, $p);
    }
    function dt($doc) {                                         // 문서 글 → 타입들
        $o = ['return' => '', 'param' => [], 'var' => [], 'tp' => [], 'gx' => [], 'mx' => [], 'dm' => [], 'dq' => [], 'se' => []];
        $x = preg_replace('/\r?\n[ \t]*\*(?!\/)/', "\n", substr($doc, 3, -2));
        if (!preg_match_all('/(?<![\w@])@(?:phpstan-|psalm-)?(return|param|var|template(?:-covariant|-contravariant)?|(?:template-)?(?:extends|implements|use)|mixin|see|method|property(?:-read|-write)?)[ \t]+/', $x, $m, PREG_OFFSET_CAPTURE | PREG_SET_ORDER)) return $o;
        foreach ($m as $q) {
            $k = $q[1][0]; $s = substr($x, $q[0][1] + strlen($q[0][0]), 1500);
            if (strncmp($k, 'template', 8) === 0 && !preg_match('/extends|implements|use/', $k)) { if (preg_match('/^(\w+)(?:[ \t]+(?:of|as)[ \t]+)?/', $s, $z)) $o['tp'][] = ['\\' . $this->r($z[1]), strpos($z[0], ' ') ? $this->docType(self::cutT(substr($s, strlen($z[0])))) : '']; continue; }
            if ($k === 'method') $s = preg_replace('/^static[ \t]+(?=\S+[ \t]+&?\w+[ \t]*\()/', '', $s);
            if ($k === 'var' && preg_match('/^\$(\w+)[ \t]+(?=\S)/', $s, $z)) { $o['var'][] = [$this->docType(self::cutT(substr($s, strlen($z[0])))), $z[1]]; continue; }
            if ($s === '' || $s[0] === '$' && strncmp($s, '$this', 5) !== 0) continue;
            $c = self::cutT($s); $r = substr($s, strlen($c)); if ($c === '') continue; $ty = $this->docType($c);
            if ($k === 'see') { if (preg_match('/^\\\\?[A-Za-z_][\w\\\\]*$/', $c)) $o['se'][] = substr($ty, 1); continue; }
            if ($k === 'return') $o['return'] = $ty;
            elseif ($k === 'param') { if (preg_match('/^\s*(?:&|\.\.\.|\s)*\$(\w+)/', $r, $z)) $o['param'][$z[1]] = $ty; }
            elseif ($k === 'var') $o['var'][] = [$ty, preg_match('/^[ \t]*\$(\w+)/', $r, $z) ? $z[1] : ''];
            elseif ($k === 'mixin') $o['mx'][] = $ty;
            elseif ($k === 'method') { if (preg_match('/^\s*&?(\w+)\s*\(/', $r, $z)) $o['dm'][strtolower($z[1])] = $ty; }
            elseif ($k[0] === 'p') { if (preg_match('/^\s*\$(\w+)/', $r, $z)) $o['dq'][$z[1]] = $ty; }
            else $o['gx'][] = $ty;
        }
        return $o;
    }
    function docAt($i) {                                        // 선언 앞의 문서 — 수식어·#[속성] 을 건너서
        for (; $i >= 0; $i--) {
            if (isset($this->docs[$i])) return $this->docs[$i]; $p = $this->S[$i - 1] ?? [0, ''];
            if (in_array($p[0], [T_PUBLIC, T_PROTECTED, T_PRIVATE, T_STATIC, T_ABSTRACT, T_FINAL, T_READONLY], true)) continue;
            if ($p[1] !== ']') return null; $d = 0;
            for ($j = $i - 1; $j >= 0; $j--) { $x = $this->S[$j]; if ($x[1] === ']') $d++; elseif (($x[1] === '[' || $x[0] === T_ATTRIBUTE) && --$d === 0) break; }
            if ($j < 0 || $this->S[$j][0] !== T_ATTRIBUTE) return null; $i = $j + 1;
        } return null;
    }
    function nty($x) { $w = strtolower($x); return $w === 'static' || $w === 'self' ? $w : ($w === 'parent' ? '' : '\\' . $this->r($x)); }
    function near($st) { for ($z = count($st) - 1; $z >= 0; $z--) if ($st[$z]) return $st[$z][0] === 'f' ? $st[$z][1] : null; return null; }   // 지금 들어 있는 이름 있는 함수(클로저 안이면 null)
    function fnOf($st) { $ix = $this->near($st); return !$ix ? null : ($ix[0] === 'm' ? $this->cls[$ix[1]]['m'][$ix[2]] : $this->fns[$ix[1]]); }
    function endOf($ix, $l) { if ($ix[0] === 'm') $this->cls[$ix[1]]['m'][$ix[2]]['e'] = $l; else $this->fns[$ix[1]]['e'] = $l; }

    /* ---- 식의 타입 — 나무로 적어 주고 푸는 것은 파이썬(phptype.py). '' 는 모름.
       [C,클래스,new 의 인자…] 글로 정해진 것 · [U,클래스] 부모 · [V,식] 변수에서 온 것 · [T,타입,문서 타입] · [P,식,속성] · [R,식,메서드,인자…] · [Q,식,상수] · [F,함수,인자…]
       [I,식,열쇠?] 원소 · [A,식] 배열 · [H,열쇠,식,…] 열쇠 있는 배열 · [K,식] X::class · [B,식,이름,몇째 인자,콜백의 몇째,인자…] 콜백 인자 · [|,식,…]
       [L,식] 클로저가 돌려주는 것 · [X,식] 값으로 든 클로저를 부름 · [S] 부른 쪽 자신(색인의 return 식에서만 $this · static) */
    function top($k) { for ($z = count($this->st) - 1; $z >= 0; $z--) if (isset($this->st[$z][$k])) return $this->st[$z][$k]; return ''; }
    function me() { $c = $this->top('c'); return $c !== '' && $c[0] === '@' ? '@' . $this->rel . ':' . substr($c, 1) : $c; }
    function cn($x) { $w = strtolower($x); if ($w === 'static' && $this->rec) return ['S']; if ($w === 'self' || $w === 'static') return ['C', $this->me()]; if ($w === 'parent') return ['U', $this->me()]; return ['C', $this->r($x)]; }
    static function un($es) { $o = []; $u = false; foreach ($es as $e) { if ($e === '') { $u = true; continue; } if ($e[0] === 'V') $e = $e[1]; foreach ($e[0] === '|' ? array_slice($e, 1) : [$e] as $q) if (!in_array($q, $o, true)) $o[] = $q; } return !$o ? '' : (count($o) === 1 && !$u ? $o[0] : ['|', ...array_slice($o, 0, 12)]); }
    static function cap($e) { return $e !== '' && strlen((string)json_encode($e)) > 1500 ? '' : $e; }
    static function mg($a, $b) { if ($a === $b) return $a; $o = []; foreach ($a + $b as $k => $_) { $p = $a[$k] ?? ''; $q = $b[$k] ?? ''; $o[$k] = $p === $q ? $p : self::cap(self::un([$p, $q])); } return $o; }
    function tt($t, $d = '') { $me = $this->me(); $f = fn($s) => $me === '' || $me[0] === '@' ? $s : preg_replace('/(?<![\\\\\w$-])(?:self|static)(?![\\\\\w-])/', '\\' . str_replace('\\', '\\\\', $me), $s); return $d ? ['T', $f($t), $f($d)] : ($t ? ['T', $f($t)] : ''); }
    function split($a, $b) { $o = []; $s = $a; for ($p = $a; $p <= $b; $p++) { if (($this->M[$p] ?? 0) > $p) { $p = $this->M[$p]; continue; } if ($this->S[$p][1] === ',') { if ($p > $s) $o[] = [$s, $p - 1]; $s = $p + 1; } } if ($s <= $b) $o[] = [$s, $b]; return $o; }
    function find($a, $b, $k) { for ($p = $a; $p <= $b; $p++) { if ($this->S[$p][0] === $k) return $p; if (($this->M[$p] ?? 0) > $p) $p = $this->M[$p]; } return -1; }
    function stop($p, $more = []) { for (; $p < $this->n; $p++) { if (isset($this->M[$p])) { if ($this->M[$p] < $p) return $p; $p = $this->M[$p]; continue; } $y = $this->S[$p]; if ($y[1] === ';' || $y[1] === ',' || $y[0] === T_CLOSE_TAG || in_array($y[0], $more, true)) return $p; } return $this->n; }
    function key($j, $i) { return $i === $j + 2 && in_array($this->S[$j + 1][0], [T_CONSTANT_ENCAPSED_STRING, T_LNUMBER], true) ? trim($this->S[$j + 1][1], "'\"") : ''; }
    function args($j, $i) { $o = []; foreach ($this->split($j + 1, $i - 1) as [$p, $q]) { if (count($o) > 3) break; $o[] = ($this->S[$p + 1][1] ?? '') === ':' || $this->S[$p][0] === T_ELLIPSIS ? '' : $this->val($p, $q); } while ($o && end($o) === '') array_pop($o); return $o; }
    function fname($x) { $s = strrpos($x, '\\'); return $x[0] === '\\' ? substr($x, 1) : ($s !== false ? $this->r($x) : ($this->uf[strtolower($x)] ?? ($this->ns ? $this->ns . '\\' : '') . $x)); }
    const ARW = [T_OBJECT_OPERATOR => 1, T_NULLSAFE_OBJECT_OPERATOR => 1];
    function cx($i) { $t = $this->S[$i] ?? [0, '']; $p = $this->S[$i - 1][0] ?? 0; return (isset(NM[$t[0]]) || $t[0] === T_STATIC) && !isset(self::ARW[$p]) && $p !== T_DOUBLE_COLON ? [$this->cn($t[1]), $i] : $this->ex($i); }
    function ex($i) {                                           // $i 에서 끝나는 식 → [타입, 시작 자리]
        $S = $this->S; $M = $this->M; $t = $S[$i] ?? [0, '']; $k = $t[0]; $x = $t[1]; $p = $S[$i - 1][0] ?? 0; $ar = isset(self::ARW[$p]);
        if ($k === T_VARIABLE) {
            if ($p === T_DOUBLE_COLON) { [$e, $s] = $this->cx($i - 2); return [$e === '' ? '' : ['P', $e, substr($x, 1)], $s]; }
            if ($ar) return ['', $this->ex($i - 2)[1]]; if ($p === '$') return ['', $i - 1];
            if ($x === '$this') return [$this->rec ? ['S'] : ['C', $this->me()], $i];
            $v = $this->V[$x] ?? ''; return [$v !== '' && ($v[0] === 'C' || $v[0] === 'U') ? ['V', $v] : $v, $i];
        }
        if (isset(NM[$k]) || $k === T_STATIC || ($p === T_DOUBLE_COLON && preg_match('/^[A-Za-z_]\w*$/', $x))) {
            if ($ar) { [$e, $s] = $this->ex($i - 2); return [$e === '' ? '' : ['P', $e, $x], $s]; }
            if ($p === T_DOUBLE_COLON) { [$e, $s] = $this->cx($i - 2); return [$e === '' ? '' : ($k === T_CLASS ? ['K', $e] : ['Q', $e, $x]), $s]; }
            return $p === T_NEW ? [$this->cn($x), $i - 1] : ['', $i];
        }
        if ($x === ']' && isset($M[$i])) {
            $j = $M[$i]; $q = $S[$j - 1] ?? [0, '']; if ($S[$j][0] === T_ATTRIBUTE) return ['', $j];
            if ($q[1] === ')' || $q[1] === ']' || $q[1] === '}' || $q[0] === T_VARIABLE || isset(NM[$q[0]]) || $q[0] === T_CONSTANT_ENCAPSED_STRING) { [$e, $s] = $this->ex($j - 1); $z = $this->key($j, $i); return [$e === '' ? '' : ($z === '' ? ['I', $e] : ['I', $e, $z]), $s]; }
            return [$this->lit($j, $i), $j];
        }
        if ($x === ')' && isset($M[$i])) {
            $j = $M[$i]; $a = $S[$j - 1] ?? [0, '']; $b = $S[$j - 2][0] ?? 0; $ar = isset(self::ARW[$b]);
            if (isset(NM[$a[0]]) || $a[0] === T_STATIC || ($ar || $b === T_DOUBLE_COLON) && preg_match('/^[A-Za-z_]\w*$/', $a[1])) {
                if ($ar || $b === T_DOUBLE_COLON) { [$e, $s] = $ar ? $this->ex($j - 3) : $this->cx($j - 3); return [$e === '' ? '' : (self::cap(['R', $e, $a[1], ...$this->args($j, $i)]) ?: self::cap(['R', $e, $a[1]])), $s]; }
                if ($b === T_NEW) { $e = $this->cn($a[1]); return [$e[0] === 'C' ? self::cap([...$e, ...$this->args($j, $i)]) ?: $e : $e, $j - 2]; }
                return [$b === T_FUNCTION ? '' : (self::cap(['F', $this->fname($a[1]), ...$this->args($j, $i)]) ?: ['F', $this->fname($a[1])]), $j - 1];
            }
            if ($a[0] === T_ARRAY) return [$this->lit($j, $i), $j - 1];
            if ($a[0] === T_CLASS) return ['', $j - 2];
            if ($a[0] === T_VARIABLE || $a[1] === ')' || $a[1] === ']') { [$e, $s] = $this->ex($j - 1); return [$e === '' ? '' : ['X', $e], $s]; }
            if (in_array($a[0], [T_ISSET, T_EMPTY, T_EXIT, T_EVAL, T_LIST, T_FUNCTION, T_FN, T_MATCH], true)) return ['', $j - 1];
            return [$this->val($j + 1, $i - 1), $j];
        }
        return ['', $i];
    }
    function lit($j, $i) {                                      // [ … ] · array( … )
        $vs = $hs = []; $all = true;
        foreach (array_slice($this->split($j + 1, $i - 1), 0, 12) as [$p, $q]) {
            if ($this->S[$p][0] === T_ELLIPSIS) { $e = $this->val($p + 1, $q); $vs[] = $e === '' ? '' : ['I', $e]; $all = false; continue; }
            $a = $this->find($p, $q, T_DOUBLE_ARROW); $e = $this->val($a < 0 ? $p : $a + 1, $q); $vs[] = $e;
            if ($a === $p + 1 && $this->S[$p][0] === T_CONSTANT_ENCAPSED_STRING) { if ($e !== '') array_push($hs, trim($this->S[$p][1], "'\""), $e); } else $all = false;
        }
        if ($all) return $hs ? self::cap(['H', ...$hs]) : ''; $e = self::un($vs); return $e === '' ? '' : self::cap(['A', $e]);
    }
    function val($a, $b) {                                      // 식 하나 통째로
        $S = $this->S; while ($a <= $b && ($S[$a][1] === '&' || $S[$a][1] === '@')) $a++;
        if ($a > $b) return ''; $k = $S[$a][0];
        if ($k === T_CLONE) return $this->val($a + 1, $b); if ($k === T_THROW) return ''; if ($k === T_STATIC && in_array($S[$a + 1][0] ?? 0, [T_FN, T_FUNCTION], true)) $k = $S[++$a][0]; if ($k === T_FN || $k === T_FUNCTION) return $this->clo($a, $b);
        if ($k === T_MATCH && ($S[$u = ($this->M[$a + 1] ?? $b) + 1][1] ?? '') === '{') { $vs = []; foreach ($this->split($u + 1, $this->M[$u] - 1) as [$p, $q]) { $z = $this->find($p, $q, T_DOUBLE_ARROW); if ($z > 0) $vs[] = $this->val($z + 1, $q); } return self::cap(self::un($vs)); }
        $q = $c = $n = -1; $d = 0;
        for ($p = $a; $p <= $b; $p++) {
            if (($this->M[$p] ?? 0) > $p) { $p = $this->M[$p]; continue; } $y = $S[$p];
            if ($y[1] === '=' && $q < 0) return $this->val($p + 1, $b);
            if ($y[1] === '?') { if ($q < 0) $q = $p; $d++; } elseif ($y[1] === ':' && $q >= 0 && --$d === 0 && $c < 0) $c = $p; elseif ($y[0] === T_COALESCE && $n < 0) $n = $p;
        }
        if ($c > 0) return self::cap(self::un([$c === $q + 1 ? $this->val($a, $q - 1) : $this->val($q + 1, $c - 1), $this->val($c + 1, $b)]));
        if ($n > 0) return self::cap(self::un([$this->val($a, $n - 1), $this->val($n + 1, $b)]));
        [$e, $s] = $this->ex($b); return $s === $a ? $e : '';
    }
    function clo($a, $b) {                                      // 클로저 → [L, 돌려주는 식] — 적힌 타입이 없으면 몸통을 앞에서부터 가볍게 훑는다
        if (isset($this->lm[$a])) return $this->lm[$a]; $this->lm[$a] = ''; $S = $this->S; $M = $this->M; $j = $a + 1; if ($S[$j][1] === '&') $j++;
        if (!isset($M[$j])) return ''; [$ps, $e] = $this->params($j); $old = $this->V; $in = $S[$a][0] === T_FN ? $old : []; $z = $e + 1; $r = '';
        if (($S[$z][0] ?? 0) === T_USE && isset($M[$z + 1])) { for ($q = $z + 2; $q < $M[$z + 1]; $q++) if ($S[$q][0] === T_VARIABLE && isset($old[$S[$q][1]])) $in[$S[$q][1]] = $old[$S[$q][1]]; $z = $M[$z + 1] + 1; }
        if (($S[$z][1] ?? '') === ':') { $z++; $r = $this->type($z); }
        if ($r !== '') return $this->lm[$a] = ['L', $this->tt($r)];
        $cb = array_filter($ps, fn($q) => !$q[0]) ? $this->cbk($a) : null;
        foreach ($ps as $qi => $q) { $ty = $this->tt($q[0]); if ($ty === '' && $cb) $ty = self::cap(['B', $cb[0], $cb[1], $cb[2], $qi, ...$cb[3]]); $in['$' . $q[1]] = $ty !== '' && $q[4] ? ['A', $ty] : $ty; }
        $this->V = $in; $o = [];
        if ($S[$a][0] === T_FN) $o[] = $this->val($z + 1, $b);
        elseif (($S[$z][1] ?? '') === '{' && isset($M[$z])) for ($p = $z + 1; $p < $M[$z]; $p++) {
            $k = $S[$p][0];
            if ($k === T_FUNCTION || $k === T_CLASS && $S[$p - 1][0] === T_NEW) { while ($p < $M[$z] && $S[$p][1] !== '{') $p = ($M[$p] ?? 0) > $p ? $M[$p] + 1 : $p + 1; $p = $M[$p] ?? $p; continue; }
            if ($k === T_YIELD || $k === T_YIELD_FROM) { $o = []; break; }
            if ($k === T_RETURN) $o[] = $this->val($p + 1, $this->stop($p + 1) - 1);
            elseif ($k === T_VARIABLE && ($S[$p + 1][1] ?? '') === '=' && !isset(self::ARW[$S[$p - 1][0]]) && $S[$p - 1][0] !== T_DOUBLE_COLON) { $E = $this->val($p + 2, $this->stop($p + 2) - 1); $this->V[$S[$p][1]] = in_array($S[$p - 1][1], [';', '{'], true) && !isset($this->V[$S[$p][1]]) ? $E : self::cap(self::un([$E, $this->V[$S[$p][1]] ?? ''])); }
        }
        $this->V = $old; $E = $o ? self::cap(self::un($o)) : ''; return $this->lm[$a] = $E === '' ? '' : ['L', $E];
    }
    function rets($src, $idx) {                                 // 타입을 안 적은 함수들의 return 식 — 색인할 때
        $this->rec = true; $this->need = $idx->need; $this->occ([], $src, $idx); if (!$this->ri) return;
        $put = function (&$m) { $q = $this->ri[$m['l'] . ':' . $m['c']] ?? null; if ($q) $m['ri'] = $q; };
        foreach ($idx->cls as &$c) foreach ($c['m'] as &$m) $put($m); unset($c, $m); foreach ($idx->fns as &$m) $put($m);
    }
    function destr($a, $b, $E, $z) {                            // [$a, 'k' => $b] = E — 자리 $z 에서 정해진다
        if ($this->S[$a][0] === T_LIST) $a++;
        if (($this->M[$a] ?? -1) !== $b) { if ($a === $b || $a + 1 === $b && $this->S[$a][1] === '&') if ($this->S[$b][0] === T_VARIABLE) $this->due[$z][] = ['set', $this->S[$b][1], $E, false]; return; }
        $n = 0; foreach ($this->split($a + 1, $b - 1) as [$p, $q]) { $r = $this->find($p, $q, T_DOUBLE_ARROW); $k = $r === $p + 1 ? trim($this->S[$p][1], "'\"") : (string)$n++; $this->destr($r > 0 ? $r + 1 : $p, $q, $E === '' ? '' : ['I', $E, $k], $z); }
    }
    function inst($a, $b) {                                     // 조건 → [참일 때 좁혀지는 변수들, 거짓일 때 좁혀지는 변수들]
        $S = $this->S; $ps = []; $s = $a; $or = $and = false;
        for ($p = $a; $p <= $b; $p++) { if (($this->M[$p] ?? 0) > $p) { $p = $this->M[$p]; continue; } $k = $S[$p][0]; if ($k === T_BOOLEAN_OR || $k === T_LOGICAL_OR) $or = true; elseif ($k === T_BOOLEAN_AND || $k === T_LOGICAL_AND) $and = true; elseif ($S[$p][1] === '?' || $k === T_COALESCE) return [[], []]; else continue; $ps[] = [$s, $p - 1]; $s = $p + 1; }
        $ps[] = [$s, $b]; if ($or && $and) return [[], []]; $yes = $no = []; $all = true;
        foreach ($ps as [$p, $q]) {
            $neg = false; while ($p < $q) { if ($S[$p][1] === '!') { $neg = !$neg; $p++; } elseif (($this->M[$p] ?? -1) === $q) { $p++; $q--; } else break; }
            if ($q !== $p + 2 || $S[$p][0] !== T_VARIABLE || $S[$p + 1][0] !== T_INSTANCEOF || !isset(NM[$S[$q][0]])) { $all = false; continue; }
            $e = ['V', $this->cn($S[$q][1])]; if ($neg) $no[$S[$p][1]][] = $e; else $yes[$S[$p][1]][] = $e;
        }
        $f = fn($m) => array_map(fn($v) => count($v) === 1 ? $v[0] : self::un($v), $m);
        if (!$or && !$and) return [$f($yes), $f($no)];
        return $or ? [$all && !$no && count($yes) === 1 ? $f($yes) : [], $f($no)] : [$f($yes), []];
    }
    function leave($i) {                                        // 이 닫는 자리 바로 앞 문장이 빠져나가나 — return · throw …
        if (($this->S[$i - 1][1] ?? '') !== ';') return 0;
        for ($p = $i - 2; $p >= 0; $p--) { if (isset($this->M[$p])) { if ($this->M[$p] > $p) break; if ($this->S[$p][1] === '}' && $this->S[$p + 1][1] !== ')' && $this->S[$p + 1][1] !== ';' && $this->S[$p + 1][1] !== ',') break; $p = $this->M[$p]; continue; } if ($this->S[$p][1] === ';' || $this->S[$p][1] === ':' && in_array($this->S[$p + 1][0], [T_RETURN, T_THROW, T_BREAK, T_CONTINUE, T_EXIT], true)) break; }
        $k = $this->S[$p + 1][0] ?? 0; return in_array($k, [T_RETURN, T_THROW, T_BREAK, T_CONTINUE, T_EXIT], true) ? $k : 0;
    }
    function close($f, $i, $nx) {                               // 갈래가 끝남 — 갈래마다의 변수를 합친다
        $V = $this->V; foreach ($f['nar'] as $x => $e) if (($V[$x] ?? '') === $e) { if (isset($f['bf'][$x])) $V[$x] = $f['bf'][$x]; else unset($V[$x]); }
        $l = $this->leave($i); $acc = $f['acc']; if (!$l || $f['b'] === T_SWITCH && $l === T_BREAK) $acc[] = $V; $b = $f['b'];
        if ($nx === T_ELSE || $nx === T_ELSEIF) { $this->chain = $acc; $this->V = $f['bf']; return; }
        if ($b === T_DO || $b === T_FINALLY || $b === T_TRY && $nx !== T_CATCH) { $this->V = $V; return; }
        if ($b !== T_ELSE) { $bf = $f['bf']; if ($l && !$f['acc']) foreach ($f['neg'] as $x => $e) $bf[$x] = $e; $acc[] = $bf; }
        if (!$acc) { $this->V = $f['bf']; return; }
        $r = array_shift($acc); foreach ($acc as $q) $r = self::mg($r, $q); $this->V = $r;
    }
    function cbk($i) {                                          // 이 클로저가 부르는 자리의 인자면 [B, …, 몇째 인자] 의 앞부분
        $S = $this->S; $p = $i - 1; if (($S[$p][0] ?? 0) === T_STATIC) $p--; $n = 0;
        for (; $p >= 0; $p--) { if (isset($this->M[$p])) { if ($this->M[$p] > $p) break; $p = $this->M[$p]; continue; } if ($S[$p][1] === ',') $n++; elseif ($S[$p][1] === ';' || $S[$p][1] === '=' || $S[$p][0] === T_DOUBLE_ARROW) return null; }
        if ($p < 1 || $S[$p][1] !== '(' || $S[$p - 1][0] !== T_STRING && $S[$p - 1][0] !== T_NAME_FULLY_QUALIFIED) return null;
        $b = $S[$p - 2][0] ?? 0; if ($b === T_NEW || $b === T_FUNCTION) return null;
        if (isset(self::ARW[$b]) || $b === T_DOUBLE_COLON) { $e = $b === T_DOUBLE_COLON ? $this->cx($p - 3)[0] : $this->ex($p - 3)[0]; return $e === '' ? null : [$e, $S[$p - 1][1], $n, []]; }
        return ['', $this->fname($S[$p - 1][1]), $n, $this->args($p, $this->M[$p])];
    }

    /* 이름이 나오는 자리 — [종류, 줄, 칸, 길이, 받는 쪽, 클래스, 함수]. 종류: m p sm sc sp(쓰는 곳) dm dp dk dc df(정의) c(클래스 이름) f(함수 부름) cb(콜백 글) s(글). m p sm sc sp cb 의 받는 쪽은 위의 식 */
    const CT = [T_IF => 1, T_ELSEIF => 1, T_ELSE => 1, T_WHILE => 1, T_FOR => 1, T_FOREACH => 1, T_SWITCH => 1, T_TRY => 1, T_CATCH => 1, T_FINALLY => 1, T_DO => 1];
    const CE = [T_ENDIF => 1, T_ENDWHILE => 1, T_ENDFOR => 1, T_ENDFOREACH => 1, T_ENDSWITCH => 1];
    const CD = [T_ELSE => 1, T_DO => 1, T_BOOLEAN_AND => 1, T_BOOLEAN_OR => 1, T_LOGICAL_AND => 1, T_LOGICAL_OR => 1, T_COALESCE => 1];
    public $need = [], $rec = false, $ri = [], $lm = [];
    public $V = [], $M = [], $due = [], $st = [], $chain = null, $rel = '', $tb = [];
    function occ($want, $src, $idx = null) {
        $S = $this->S; $n = $this->n; $o = []; $pend = []; $pe = -1; $L = array_fill_keys($want, 1);
        $st = &$this->st; $V = &$this->V; $due = &$this->due; $top = fn($k) => $this->top($k);
        for ($i = 0, $q = []; $i < $n; $i++) { $k = $S[$i][0]; if ($k === '(' || $k === '[' || $k === '{' || $k === T_CURLY_OPEN || $k === T_DOLLAR_OPEN_CURLY_BRACES || $k === T_ATTRIBUTE) $q[] = $i; elseif (($k === ')' || $k === ']' || $k === '}') && $q) { $b = array_pop($q); $this->M[$b] = $i; $this->M[$i] = $b; } }
        $M = $this->M; if (!$idx) { $idx = new P($src); $idx->run(); } $cm = [];
        foreach ($idx->cls as $c) $cm[$c['l'] . ':' . $c['c']] = $c; $this->ns = ''; $this->use = $this->uf = $this->uc = [];
        for ($i = 0; $i < $n; $i++) {
            $t = $S[$i]; $k = $t[0]; $x = $t[1]; $pv = $S[$i - 1] ?? [0, '']; $nx = $S[$i + 1] ?? [0, ''];
            if (isset($due[$i])) foreach (array_reverse($due[$i]) as $u) {   // 나중에 걸어 둔 것부터
                if ($u[0] === 'set') { if ($u[2] !== '' || !$u[3]) $V[$u[1]] = $u[3] ? self::cap(self::un([$V[$u[1]] ?? '', $u[2]])) : self::cap($u[2]); }
                elseif ($u[0] === 'all') $V = $u[1];
                elseif ($u[0] === 'one') { if (($V[$u[1]] ?? '') === $u[3]) $V[$u[1]] = $u[2]; }
                elseif ($u[0] === 'snap') $pend[$u[1]]['bf'] = $V;
            }
            if ($k === T_NAMESPACE && (isset(NM[$nx[0]]) || $nx[1] === '{')) { $this->ns = isset(NM[$nx[0]]) ? $nx[1] : ''; $this->use = $this->uf = $this->uc = []; $i += isset(NM[$nx[0]]) ? 1 : 0; continue; }
            if ($k === T_USE && !$top('c') && $pv[1] !== ')' && !$top('fn')) {
                $j = $this->useStmt($i); $pre = '';
                for ($u = $i; $u < $j; $u++) { $q = $S[$u]; if (($S[$u + 1][1] ?? '') === '{') { $pre = rtrim($q[1] === '\\' ? $S[$u - 1][1] : $q[1], '\\') . '\\'; } if (isset(NM[$q[0]]) && ($S[$u - 1][0] ?? 0) !== T_AS) { $f = ltrim((($S[$u + 1][1] ?? '') === '{' ? '' : $pre) . $q[1], '\\'); $s = strrpos('\\' . $q[1], '\\'); if (isset($L[strtolower(substr($q[1], $s))])) $o[] = ['u', $q[2], $q[3] + $s, strlen($q[1]) - $s, $f, '', '', ($S[$u + 1][0] ?? 0) === T_AS ? 1 : 0]; } }
                $i = $j; continue;
            }
            if (isset($cm[$t[2] . ':' . $t[3]]) && $k !== T_ATTRIBUTE) { $cr = $cm[$t[2] . ':' . $t[3]]; $j = $i; if ($cr['n'] === '' && ($S[$j + 1][1] ?? '') === '(') $j = $this->skip($j + 1, '(', ')'); while ($j < $n && $S[$j][1] !== '{') $j++; $pend[$j] = ['c' => $cr['n'] ?: '@' . $cr['l'], 'fn' => '', 'tp' => $cr['tp'] ?? []]; $this->tb = $this->tpl($cr['tp'] ?? []); }
            if (isset($this->docs[$i]) && strpos($this->docs[$i][1], '@var')) foreach ($this->dt($this->docs[$i][1])['var'] as [$ty, $nm]) if ($nm !== '') $V['$' . $nm] = $this->tt($ty);
            if ($k === T_FUNCTION || $k === T_FN) {
                $j = $i + 1; if (($S[$j][1] ?? '') === '&') $j++; $nm = $k === T_FUNCTION && ($S[$j][1] ?? '(') !== '(' ? $S[$j] : null; $pj = $j; while ($pj < $n && $S[$pj][1] !== '(') $pj++;
                [$ps, $e] = $this->params($pj); $pe = max($pe, $e); $old = $V; $in = $k === T_FN ? $V : []; $rf = $dp = []; $cb = null;
                if ($nm) { $d = $this->docAt($i); if ($d) { $d = $this->dt($d[1]); $this->tb = $this->tpl($top('tp') ?: []) + $this->tpl($d['tp']); if ($d['tp']) $d = $this->dt($this->docAt($i)[1]); $dp = $d['param']; } elseif ($top('c')) $this->tb = $this->tpl($top('tp') ?: []); }
                elseif (array_filter($ps, fn($q) => !$q[0])) $cb = $this->cbk($i);
                if (!$nm && $k === T_FUNCTION && ($S[$e + 1][0] ?? 0) === T_USE && isset($M[$e + 2])) for ($q = $e + 3; $q < $M[$e + 2]; $q++) if ($S[$q][0] === T_VARIABLE) { if (isset($V[$S[$q][1]])) $in[$S[$q][1]] = $V[$S[$q][1]]; if ($S[$q - 1][1] === '&') $rf[] = $S[$q][1]; }
                foreach ($ps as $qi => $q) { $ty = $this->tt($q[0], $dp[$q[1]] ?? ''); if ($ty === '' && $cb) $ty = self::cap(['B', $cb[0], $cb[1], $cb[2], $qi, ...$cb[3]]); if ($ty !== '' && $q[4]) $ty = ['A', $ty]; $in['$' . $q[1]] = $ty; }
                $V = $in;
                $b = $e; while ($b < $n && $S[$b][1] !== '{' && $S[$b][1] !== ';') { if ($k === T_FN && $S[$b][0] === T_DOUBLE_ARROW) break; $b++; }
                if ($k === T_FN) $due[$this->stop($b + 1)][] = ['all', $old]; elseif (($S[$b][1] ?? '') === '{') $pend[$b] = ($nm ? ['fn' => $nm[1], 'fl' => $nm[2], 'fk' => $nm[2] . ':' . $nm[3]] : ['fk' => '']) + ['sv' => $old, 'rf' => $rf];
                if ($nm && isset($L[strtolower($nm[1])])) $o[] = [$top('c') && $st && end($st) && isset(end($st)['c']) ? 'dm' : 'df', $nm[2], $nm[3], strlen($nm[1]), '', $top('c'), $nm[1]];
                if ($nm) { $i = $j; } continue;
            }
            if ($this->rec && $k === T_RETURN && isset($this->need[$q = $top('fk')]) && count($this->ri[$q] ?? []) < 5) { $E = $this->val($i + 1, $this->stop($i + 1) - 1); if ($E !== '' && !in_array($E, $this->ri[$q] ?? [], true)) $this->ri[$q][] = $E; }
            if (isset(self::CT[$k]) && $pv[0] !== T_DOUBLE_COLON) {
                $e = $nx[1] === '(' && isset($M[$i + 1]) ? $M[$i + 1] : $i; $b = $e + 1; $y = $S[$b][1] ?? ''; $alt = $y === ':';
                if ($alt && ($k === T_ELSE || $k === T_ELSEIF) && $st && isset(end($st)['alt'])) $this->close(array_pop($st), $i, $k);
                $nar = $neg = []; if ($e > $i && $y !== ';' && ($k === T_IF || $k === T_ELSEIF || $k === T_WHILE)) [$nar, $neg] = $this->inst($i + 2, $e - 1);
                $acc = $k === T_ELSE || $k === T_ELSEIF || $k === T_IF && $pv[0] === T_ELSE ? $this->chain ?? [] : []; if ($k !== T_ELSE || $nx[0] !== T_IF) $this->chain = null;
                foreach ($nar as $v => $ty) $due[$b][] = ['set', $v, $ty, false];
                if ($k === T_FOREACH && $e > $i) {
                    $a = $this->find($i + 2, $e - 1, T_AS);
                    if ($a > 0) { $E = $this->val($i + 2, $a - 1); $z = $this->find($a + 1, $e - 1, T_DOUBLE_ARROW);
                        if (isset($this->docs[$i]) && strpos($this->docs[$i][1], '@var')) foreach ($this->dt($this->docs[$i][1])['var'] as [$ty, $nm]) if ($nm !== '') $due[$b][] = ['set', '$' . $nm, $this->tt($ty), false];
                        if ($z > 0 && $S[$a + 1][0] === T_VARIABLE) $due[$b][] = ['set', $S[$a + 1][1], '', false];
                        $this->destr($z > 0 ? $z + 1 : $a + 1, $e - 1, $E === '' ? '' : ['I', $E], $b); }
                }
                if ($k === T_CATCH) { $z = $i + 2; $ty = $this->type($z); if (($S[$z][0] ?? 0) === T_VARIABLE) $due[$b][] = ['set', $S[$z][1], $this->tt($ty), false]; }
                if ($y === '{' || $alt) { $pend[$b] = ['b' => $k, 'bf' => $V, 'acc' => $acc, 'nar' => $nar, 'neg' => $neg] + ($alt ? ['alt' => 1] : []); $due[$b][] = ['snap', $b]; }
                elseif ($nar) { $z = $this->stop($b); foreach ($nar as $v => $ty) $due[$z][] = ['one', $v, $V[$v] ?? '', $ty]; }
                elseif ($neg && in_array($S[$b][0] ?? 0, [T_RETURN, T_THROW, T_CONTINUE, T_BREAK, T_EXIT], true)) foreach ($neg as $v => $ty) $due[$this->stop($b)][] = ['set', $v, $ty, false];
            }
            if (isset(self::CE[$k]) && $st && isset(end($st)['alt'])) $this->close(array_pop($st), $i, 0);
            if (($k === T_CASE || $k === T_DEFAULT) && $st && (end($st)['b'] ?? 0) === T_SWITCH && $nx[0] !== T_DOUBLE_ARROW) {
                $z = count($st) - 1; $l = $this->leave($i); if ($pv[1] !== '{') { if (!$l || $l === T_BREAK) $st[$z]['acc'][] = $V; $V = $l ? $st[$z]['bf'] : self::mg($st[$z]['bf'], $V); }
            }
            if ($k === T_STRING && $nx[1] === '(' && strcasecmp($x, 'assertInstanceOf') === 0 && isset(NM[$S[$i + 2][0] ?? 0]) && ($S[$i + 3][0] ?? 0) === T_DOUBLE_COLON && strtolower($S[$i + 4][1] ?? '') === 'class' && ($S[$i + 5][1] ?? '') === ',' && ($S[$i + 6][0] ?? 0) === T_VARIABLE && isset($M[$i + 1])) {
                $due[$this->stop($M[$i + 1] + 1)][] = ['set', $S[$i + 6][1], ['V', $this->cn($S[$i + 2][1])], false];   // 12-19 PHPUnit $this->assertInstanceOf(X::class, $v) — 다음 줄부터 $v 는 X (PHPStan PHPUnit 확장과 같게)
            }
            if ($k === T_INSTANCEOF && $pv[0] === T_VARIABLE && isset(NM[$nx[0]])) {
                $q = $S[$i - 2][1] ?? ''; $e = ['V', $this->cn($nx[1])];
                if ($q === '(' && in_array(strtolower($S[$i - 3][1] ?? ''), ['assert', 'asserttrue'], true)) $due[$this->stop($M[$i - 2] + 1)][] = ['set', $pv[1], $e, false];
                elseif ($q !== '!' && !($q === '(' && ($S[$i - 3][1] ?? '') === '!') && !isset(self::ARW[$S[$i - 2][0] ?? 0]) && $S[$i - 2][0] !== T_DOUBLE_COLON) { $due[$this->stop($i + 2, [T_BOOLEAN_OR, T_LOGICAL_OR, ':'])][] = ['one', $pv[1], $V[$pv[1]] ?? '', $e]; $V[$pv[1]] = $e; }
            }
            if ($k === T_VARIABLE && $i > $pe && $pv[0] !== T_DOUBLE_COLON && !isset(self::ARW[$pv[0]]) && $pv[1] !== '$' && $x !== '$this' && ($nx[1] === '=' || $nx[1] === '[' || $nx[0] === T_COALESCE_EQUAL)) {
                $e = $i + 1; $ks = []; while (($S[$e][1] ?? '') === '[' && isset($M[$e])) { $ks[] = $this->key($e, $M[$e]); $e = $M[$e] + 1; }
                if (($S[$e][1] ?? '') === '=' || ($S[$e][0] ?? 0) === T_COALESCE_EQUAL) {
                    $z = $this->stop($e + 1); $E = $this->val($e + 1, $z - 1);
                    if (!$ks && isset($this->docs[$i]) && strpos($this->docs[$i][1], '@var')) foreach ($this->dt($this->docs[$i][1])['var'] as [$ty, $nm]) if ($nm === '' || '$' . $nm === $x) $E = $this->tt($ty);
                    foreach (array_reverse($ks) as $q) if ($E !== '') $E = $q === '' ? ['A', $E] : ['H', $q, $E];
                    $due[$z][] = ['set', $x, $E, $ks || $S[$e][1] !== '=' || $pv[1] === ')' || $pv[1] === '?' || $pv[1] === ':' || isset(self::CD[$pv[0]])];
                }
            } elseif (($k === '[' || $k === T_LIST) && in_array($pv[1], [';', '{', '}', ')'], true) && isset($M[$j = $k === '[' ? $i : $i + 1]) && ($S[$M[$j] + 1][1] ?? '') === '=') { $z = $this->stop($M[$j] + 2); $this->destr($j, $M[$j], $this->val($M[$j] + 2, $z - 1), $z); }
            if (isset(NM[$k])) {
                $s = $k === T_STRING ? 0 : strrpos($x, '\\') + 1; $w = substr($x, $s);
                if (isset($L[strtolower($w)])) {
                    $at = [$t[2], $t[3] + $s, strlen($w)]; $c = $top('c'); $f = $top('fn');
                    if ($k === T_STRING && isset(self::ARW[$pv[0]])) $o[] = [$nx[1] === '(' ? 'm' : 'p', ...$at, $this->ex($i - 2)[0], $c, $f];
                    elseif ($k === T_STRING && $pv[0] === T_DOUBLE_COLON) $o[] = [$nx[1] === '(' ? 'sm' : 'sc', ...$at, $this->cx($i - 2)[0], $c, $f];
                    elseif (in_array($pv[0], [T_CLASS, T_INTERFACE, T_TRAIT, T_ENUM], true)) $o[] = ['dc', ...$at, ($this->ns ? $this->ns . '\\' : '') . $w, $c, $f];
                    elseif ($c && $st && end($st) && isset(end($st)['c']) && ($pv[0] === T_CONST || $pv[0] === T_CASE || $nx[1] === '=' && $pv[0] !== T_VARIABLE && $this->backConst($i))) $o[] = ['dk', ...$at, '', $c, $f];
                    elseif ($pv[0] === T_CONST) $o[] = ['dk', ...$at, '', '', $f];
                    elseif ($nx[1] === '(' && $pv[0] !== T_NEW && $pv[0] !== T_ATTRIBUTE) $o[] = ['f', ...$at, $this->fname($x), $c, $f];
                    elseif ($nx[1] === ':' && ($pv[1] === '(' || $pv[1] === ',')) $o[] = ['na', ...$at, '', $c, $f];
                    else $o[] = ['c', ...$at, $this->r($x), $c, $f, ($this->uc[$x] ?? '')];
                }
            } elseif ($k === T_VARIABLE && isset($L[strtolower(substr($x, 1))])) {
                $c = $top('c'); $f = $top('fn'); $at = [$t[2], $t[3] + 1, strlen($x) - 1];
                if ($pv[0] === T_DOUBLE_COLON) $o[] = ['sp', ...$at, $this->cx($i - 2)[0], $c, $f];
                elseif ($c && $st && end($st) && isset(end($st)['c'])) { $q = $i - 1; $pr = false; for ($d = 0; $q > 0; $q--) { $y = $S[$q][1]; if ($y === ')') $d++; if ($y === '(') { if ($d === 0) { $pr = true; break; } $d--; } if ($y === ';' || $y === '}' || $y === '{') break; } if (!$pr) $o[] = ['dp', ...$at, '', $c, $f]; else { $o[] = ['v', ...$at, '', $c, $S[$q - 1][1] ?? '', in_array($pv[0], [T_PUBLIC, T_PROTECTED, T_PRIVATE, T_READONLY], true) || $this->promo($i) ? 1 : 0]; } }
                else $o[] = ['v', ...$at, '', $c, $f];
            } elseif ($k === T_CONSTANT_ENCAPSED_STRING || $k === T_ENCAPSED_AND_WHITESPACE || $k === T_INLINE_HTML) {
                // 12-19 시험 대역 — $mock->method('x') · ->expects(…)->method('x') · Mockery ->shouldReceive('x'): 받는 쪽 식을 남겨 대역의 클래스로 가린다
                if ($k === T_CONSTANT_ENCAPSED_STRING && $pv[1] === '(' && $nx[1] === ')' && isset($L[strtolower($q = substr($x, 1, -1))]) && ($S[$i - 2][0] ?? 0) === T_STRING && in_array(strtolower($S[$i - 2][1]), ['method', 'shouldreceive'], true) && isset(self::ARW[$S[$i - 3][0] ?? 0])) { $o[] = ['mk', $t[2], $t[3] + 1, strlen($q), $this->ex($i - 4)[0], $top('c'), $top('fn')]; continue; }
                if ($k === T_CONSTANT_ENCAPSED_STRING && isset($L[strtolower($q = substr($x, 1, -1))]) && $pv[1] === ',' && in_array($S[$i - 1 - 1][1] ?? '', ['$this', 'class', 'self'], true) | (($S[$i - 2][0] ?? 0) === T_CLASS) | (($S[$i - 2][0] ?? 0) === T_VARIABLE)) {
                    $z = $S[$i - 2]; $r = $z[0] === T_CLASS ? $this->cx($i - 4)[0] : $this->ex($i - 2)[0];
                    $h = $S[$i - 3][1] ?? ''; if (strtolower($z[1]) === 'class') $h = $S[$i - 5][1] ?? '';
                    if (($h === '[' || $h === '(') && ($nx[1] === ']' || $nx[1] === ')')) { $o[] = ['cb', $t[2], $t[3] + 1, strlen($q), $r, $top('c'), $top('fn')]; continue; }
                }
                foreach ($L as $w => $_) { $w = (string)$w; $off = 0; while (($p = stripos($x, $w, $off)) !== false) { $off = $p + strlen($w); if (cutw($x, $p, $off, $w, '/\w/')) continue; $b = substr($x, 0, $p); $nl = substr_count($b, "\n"); $o[] = ['s', $t[2] + $nl, $nl ? $p - strrpos($b, "\n") - 1 : $t[3] + $p, strlen($w), '', $top('c'), $top('fn')]; } }
            }
            if ($k === '{' || $k === T_CURLY_OPEN || $k === T_DOLLAR_OPEN_CURLY_BRACES || $k === ':' && isset($pend[$i])) $st[] = $pend[$i] ?? null;
            elseif ($k === '}' && ($f = array_pop($st))) {
                if (isset($f['sv'])) { $z = $f['sv']; foreach ($f['rf'] as $q) $z[$q] = self::un([$z[$q] ?? '', $V[$q] ?? '']); $V = $z; } elseif (isset($f['b'])) $this->close($f, $i, $nx[0]);
            }
        }
        foreach (toks($src) as $t) if ($t[0] === T_DOC_COMMENT || $t[0] === T_COMMENT) foreach ($L as $w => $_) { $w = (string)$w; $x = $t[1]; $off = 0; while (($p = stripos($x, $w, $off)) !== false) { $off = $p + strlen($w); if (cutw($x, $p, $off, $w, '/[\w$]/')) continue; $b = substr($x, 0, $p); $nl = substr_count($b, "\n"); preg_match('/[\w\\\\\x80-\xff]*$/', $b, $mm); $full = $mm[0] . $w; preg_match('/([\w\\\\\x80-\xff]+)::\$?$/', $b, $m2); $o[] = ['d', $t[2] + $nl, $nl ? $p - strrpos($b, "\n") - 1 : $t[3] + $p, strlen($w), $this->r($full), '', '', $m2 ? $this->r($m2[1]) : '']; } }
        return $o;
    }
    function calls() {                                          // [줄, 칸, 이름, new?, [[줄, 칸, 종류, 이름], …]] — 종류: lit named spread var etc
        $S = $this->S; $o = [];
        for ($i = 0; $i + 1 < $this->n; $i++) {
            if (!isset(NM[$S[$i][0]]) || $S[$i + 1][1] !== '(') continue;
            $p = $S[$i - 1][0] ?? 0; if ($p === T_FUNCTION || ($S[$i - 1][1] ?? '') === '&' && ($S[$i - 2][0] ?? 0) === T_FUNCTION || $p === T_FN) continue;
            $e = $this->skip($i + 1, '(', ')'); $as = []; $d = 0; $st = $i + 2;
            for ($j = $i + 2; $j <= $e; $j++) {
                $x = $S[$j][1]; if ($j < $e && in_array($x, ['(', '[', '{'], true) || $S[$j][0] === T_CURLY_OPEN || $S[$j][0] === T_ATTRIBUTE) $d++; elseif ($j < $e && in_array($x, [')', ']', '}'], true)) $d--;
                if (($x === ',' && $d === 0) || $j === $e) {
                    if ($j > $st) { $t = $S[$st]; $l = $S[$j - 1]; $k = $t[0] === T_ELLIPSIS ? 'spread' : (($S[$st + 1][1] ?? '') === ':' && $t[0] === T_STRING ? 'named' : ($j === $st + 1 && in_array($t[0], [T_CONSTANT_ENCAPSED_STRING, T_LNUMBER, T_DNUMBER], true) || in_array(strtolower($t[1]), ['true', 'false', 'null', '[', '"', '-'], true) ? 'lit' : 'etc'));
                        $nm = $l[0] === T_VARIABLE && $j === $st + 1 ? substr($l[1], 1) : ($l[0] === T_STRING && ($S[$j - 2][0] ?? 0) === T_OBJECT_OPERATOR ? $l[1] : ''); $as[] = [$t[2], $t[3], $k, $nm]; }
                    $st = $j + 1;
                }
            }
            if ($as) { $s = strrpos('\\' . $S[$i][1], '\\'); $o[] = [$S[$i][2], $S[$i][3] + $s, substr($S[$i][1], $s), $p === T_NEW ? 1 : 0, $as]; }
        }
        return $o;
    }
    function promo($i) { for ($q = $i - 1; $q > 0; $q--) { $y = $this->S[$q]; if (in_array($y[0], [T_PUBLIC, T_PROTECTED, T_PRIVATE, T_READONLY], true)) return true; if ($y[1] === ',' || $y[1] === '(' || $y[1] === '{') return false; } return false; }
    function backConst($i) { for ($q = $i - 1; $q > 0; $q--) { $y = $this->S[$q]; if ($y[0] === T_CONST) return true; if ($y[1] === ';' || $y[1] === '{' || $y[1] === '}') return false; } return false; }
}
function ty($t) { if (!$t) return ''; $s = (string)$t; return preg_replace_callback('/[A-Za-z_][\w\\\\]*/', fn($m) => isset(PRIM[strtolower($m[0])]) ? $m[0] : '\\' . $m[0], $s); }
function pars($f) { $ps = [];
    foreach ($f->getParameters() as $p) { $d = null; if ($p->isOptional() && !$p->isVariadic()) { try { $d = $p->isDefaultValueAvailable() ? ($p->getDefaultValueConstantName() ?: str_replace("\n", '', var_export($p->getDefaultValue(), true))) : 'null'; } catch (Throwable $e) { $d = 'null'; } } $ps[] = [ty($p->getType()), $p->name, $d === 'NULL' ? 'null' : $d, $p->isPassedByReference(), $p->isVariadic(), '', 0, 0]; }
    return $ps; }
function builtin() {
    $o = [];
    foreach (array_merge(get_declared_classes(), get_declared_interfaces(), get_declared_traits()) as $n) {
        $r = new ReflectionClass($n); if (!$r->isInternal()) continue;
        $c = ['n' => $n, 'k' => $r->isInterface() ? 'interface' : 'class', 'l' => 0, 'c' => 0, 'x' => $r->getParentClass() ? [$r->getParentClass()->name] : [], 'i' => $r->getInterfaceNames(), 't' => [], 'm' => [], 'p' => [], 'q' => [], 'a' => $r->isAbstract() ? 1 : 0, 'f' => $r->isFinal() ? 1 : 0, 'e' => 0, 'b' => 0];
        foreach ($r->getMethods() as $m) { if ($m->class !== $n || $m->isPrivate()) continue; $ps = pars($m);
            $c['m'][] = ['n' => $m->name, 'l' => 0, 'c' => 0, 's' => $m->isStatic() ? 1 : 0, 'v' => $m->isProtected() ? 'protected' : 'public', 'a' => $m->isAbstract() ? 1 : 0, 'f' => $m->isFinal() ? 1 : 0, 'g' => $ps, 'r' => ty($m->getReturnType() ?: $m->getTentativeReturnType()), 'h' => 0, 'e' => 0]; }
        foreach ($r->getReflectionConstants() as $q) if ($q->class === $n) $c['q'][] = ['n' => $q->name, 'l' => 0, 'c' => 0, 'v' => 'public', 'o' => 0];
        $o[] = $c;
    }
    $f = array_map(fn($n) => ['n' => $n, 'l' => 0, 'c' => 0, 'g' => pars($r = new ReflectionFunction($n)), 'r' => ty($r->getReturnType() ?: $r->getTentativeReturnType())], get_defined_functions()['internal']);
    return ['ns' => '', 'cls' => $o, 'fns' => $f, 'names' => ''];
}
$J = JSON_INVALID_UTF8_SUBSTITUTE | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE;
while (($l = fgets(STDIN)) !== false) {
    $q = json_decode($l, true); if (!$q) continue;
    if (($q['op'] ?? '') === 'builtin') { echo json_encode(builtin(), $J), "\n"; continue; }
    $s = isset($q['s']) ? base64_decode($q['s']) : file_get_contents($q['f']);
    if (!isset($q['s']) && preg_match('/[\x80-\xff]/', $s) && !preg_match('//u', $s)) { echo "{\"enc\":1}\n"; continue; }   // CP949 — 파이썬이 UTF-8 로 바꿔 다시 준다
    try { $p = new P($s); $p->rel = $q['n'] ?? ''; if (isset($q['w'])) $r = $p->occ($q['w'], $s); elseif (!empty($q['calls'])) $r = $p->calls(); elseif (!empty($q['u'])) { $r = $p->run(); $r['uses'] = $p->uses; } else { $r = $p->run(); if ($p->need) { $z = new P($s); $z->rel = $p->rel; try { $z->rets($s, $p); $r['cls'] = $p->cls; $r['fns'] = $p->fns; } catch (Throwable $e) {} } } } catch (Throwable $e) { $r = ['err' => $e->getMessage() . ' @' . $e->getLine()]; }
    echo json_encode($r, $J), "\n";
}
'''


def php_exe():
    return shutil.which("php")


def utf8(b):
    """파일 바이트 → UTF-8 바이트. 한국 회사 소스에 흔한 CP949 면 바꾼다(편집기가 읽는 법 ide.decode 와 같은 순서)."""
    try:
        b.decode("utf-8")
        return b
    except UnicodeDecodeError:
        r = ide.decode(b)                                      # 한 파일에 둘이 섞였으면 줄마다 가린다
        return b if r.get("binary") else (b"\xef\xbb\xbf" if r["bom"] else b"") + r["text"].encode("utf-8")


def _run(reqs, where):
    """요청 줄들 → 답 줄들. UTF-8 이 아닌 파일은 바꿔서 한 번 더."""
    res = _php(reqs, where)
    again = [i for i, v in enumerate(res) if isinstance(v, dict) and v.get("enc")]
    todo = []
    for i in again:
        try:
            with open(reqs[i]["f"], "rb") as h:
                q = dict(reqs[i], s=base64.b64encode(utf8(h.read())).decode())
        except OSError:
            q = dict(reqs[i], s="")
        q.pop("f", None)
        todo.append(q)
    for i, v in zip(again, _php(todo, where) if todo else []):
        res[i] = v
    return res


def _php(reqs, where):
    """php 를 돌린다 — 큰 일은 여러 개로 나눈다."""
    exe = php_exe()
    if not exe:
        raise ValueError("PHP 기능은 이 PC 에 php 가 있어야 합니다(PATH) — 코드를 돌리지 않고 글을 읽는 데만 씁니다")
    os.makedirs(where, exist_ok=True)
    sc = os.path.join(where, "phpindex-%s.php" % hashlib.sha1(SCRIPT.encode()).hexdigest()[:10])
    if not os.path.exists(sc):
        with open(sc, "w", encoding="utf-8", newline="\n") as f:
            f.write(SCRIPT)
    n = min(max(1, (os.cpu_count() or 2) // 2), 6, 1 + len(reqs) // 150)
    parts, outs = [reqs[i::n] for i in range(n)], [[] for _ in range(n)]
    args = [exe, "-n", sc]
    if os.name != "nt":
        args = [exe, sc]                                       # 리눅스 배포판은 tokenizer 가 확장일 수 있다

    def go(i):
        data = "".join(json.dumps(r) + "\n" for r in parts[i]).encode()
        try:
            r = subprocess.run(args, input=data, capture_output=True, timeout=600, creationflags=NOWIN)
            outs[i] = r.stdout.decode("utf-8", "replace").splitlines()
        except (OSError, subprocess.SubprocessError):
            outs[i] = []
    ts = [threading.Thread(target=go, args=(i,)) for i in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    res = [None] * len(reqs)
    for i in range(n):
        for k, l in enumerate(outs[i]):
            j = i + k * n
            if j < len(res):
                try:
                    res[j] = json.loads(l)
                except ValueError:
                    pass
    return res


def low(s):
    return s.lower().lstrip("\\")


def _worktree(d):
    """git 워크트리 폴더인가 — .git 이 파일이고 gitdir 이 …/worktrees/… (서브모듈은 …/modules/… 라 그대로 둔다)."""
    g = os.path.join(d, ".git")
    if not os.path.isfile(g):
        return False
    try:
        with open(g, encoding="utf-8", errors="replace") as h:
            return "/worktrees/" in h.read(600).replace("\\", "/")
    except OSError:
        return False


class Index(phptype.Types):
    """작업 폴더 하나의 PHP 색인."""

    def __init__(self, root, store):
        self.root, self.store = root, store
        self.lock = threading.RLock()
        self.f = {}                                            # rel → [sig, 자료]
        self.t = 0
        self.gen = 0
        self.state = "new"
        self.cls = self.kids = self.fns = {}
        self.bg = None                                         # 뒤에서 도는 새로 고침(F12 가 기다리지 않게)
        self.cfile = os.path.join(store, "ix-%s.json.gz" % hashlib.sha1(os.path.normcase(root).encode()).hexdigest()[:16])

    # ------------------------------------------------------ 만들기
    def _walk(self):
        out, st = [], [(self.root, "")]
        while st:
            d, rel = st.pop()
            try:
                es = list(os.scandir(d))
            except OSError:
                continue
            # 12-19 안에 든 git 워크트리(.git 이 파일, gitdir …/worktrees/…)는 같은 저장소의 또 한 벌 — 빼야 정의가 겹치지 않고 한도(6만)에 안 걸린다
            # (C:\link-workspace 는 .wt-link-* 아홉 벌 9만 개로 잘리고 454초 걸렸다). 워크트리는 작업대가 따로 연다. 이미 읽은 목록으로 보니 stat 이 늘지 않는다
            if rel and any(e.name == ".git" for e in es) and _worktree(d):
                continue
            for e in es:
                try:
                    if e.is_dir(follow_symlinks=False):
                        if e.name not in SKIP and not (rel == "storage/" and e.name == "framework"):
                            st.append((e.path, rel + e.name + "/"))
                    elif e.name.lower().endswith(EXT):
                        s = e.stat()
                        if s.st_size <= MAXB:
                            out.append((rel + e.name, [s.st_mtime_ns, s.st_size]))
                except OSError:
                    continue
            if len(out) > MAXF:
                break
        return out

    def refresh(self, force=False, age=4):
        with self.lock:
            if not force and self.state == "on" and time.time() - self.t < age:
                return self
            if self.state == "new":
                try:
                    with gzip.open(self.cfile, "rt", encoding="utf-8") as fh:
                        v = json.load(fh)
                    if v.get("v") == VER:
                        self.f = v["f"]
                except (OSError, ValueError, EOFError):
                    pass
                self.state = "build"
            cur = self._walk()
            todo = [(r, s) for r, s in cur if r not in self.f or self.f[r][0] != s]
            gone = set(self.f) - {r for r, _ in cur} - {BUILTIN}
            if BUILTIN not in self.f:
                self.f[BUILTIN] = [0, _run([{"op": "builtin"}], self.store)[0] or {"cls": [], "fns": [], "names": ""}]
                gone = gone or {""}
            for r in gone:
                self.f.pop(r, None)
            if todo:
                for (r, s), v in zip(todo, _run([{"f": os.path.join(self.root, r), "n": r} for r, _ in todo], self.store)):
                    self.f[r] = [s, v if isinstance(v, dict) and "err" not in v else {"cls": [], "fns": [], "names": " ", "bad": 1}]
            if todo or gone or not self.cls:
                self._link()
                if len(todo) > 20 or not os.path.exists(self.cfile):
                    self._save()
            self.t, self.state = time.time(), "on"
            return self

    def _save(self):
        try:
            with gzip.open(self.cfile + ".tmp", "wt", encoding="utf-8", compresslevel=3) as fh:
                json.dump({"v": VER, "f": self.f}, fh, ensure_ascii=False, separators=(",", ":"))
            os.replace(self.cfile + ".tmp", self.cfile)
        except OSError:
            pass

    def _link(self):
        self.gen += 1
        self.memo = {}
        cls, kids, fns = {}, {}, {}
        for f, (_s, d) in self.f.items():
            for c in d.get("cls") or []:
                c["file"] = f
                cls.setdefault(low(c["n"]) if c["n"] else "@%s:%d" % (f, c["l"]), []).append(c)
            for m in d.get("fns") or []:
                m["file"] = f
                fns.setdefault(low(m["n"]), []).append(m)
        for k, cs in cls.items():                             # 같은 이름이 여럿이면 프로젝트 것을 앞으로
            if len(cs) > 1:
                cs.sort(key=lambda c: (c["file"] == BUILTIN, vendor(c["file"]), c["file"]))
            for c in cs:
                for p in c["x"] + c["i"] + c["t"]:
                    kids.setdefault(low(p), set()).add(k)
        self.cls, self.kids, self.fns = cls, kids, fns

    # ------------------------------------------------------ 관계
    def get(self, n):
        v = self.cls.get(low(n))
        return v[0] if v else None

    def key(self, c):
        return low(c["n"]) if c["n"] else "@%s:%d" % (c["file"], c["l"])

    def ups(self, k, seen=None):
        """위쪽 전부(자기 빼고) — 가까운 것부터. 트레이트 → 부모 → 인터페이스."""
        out, q, seen = [], [k], {k}
        while q:
            n = q.pop(0)
            for c in self.cls.get(n, [])[:1]:
                for p in c["t"] + c["x"] + c["i"]:
                    p = low(p)
                    if p not in seen:
                        seen.add(p)
                        out.append(p)
                        q.append(p)
        return out

    def downs(self, k):
        out, q, seen = [], [k], {k}
        while q:
            for p in sorted(self.kids.get(q.pop(0), ())):
                if p not in seen:
                    seen.add(p)
                    out.append(p)
                    q.append(p)
        return out

    def own(self, k, kind, name):
        """그 클래스에 직접 적힌 것 — kind: m · p · q."""
        for c in self.cls.get(k, [])[:1]:
            for m in c[kind]:
                if m["n"] == name or kind == "m" and m["n"].lower() == name.lower():
                    return c, m
        return None

    def find(self, k, kind, name):
        """물려받은 것까지 — 처음 만나는 정의 (클래스, 것)."""
        for x in [k] + self.ups(k):
            r = self.own(x, kind, name)
            if r and (x == k or r[1]["v"] != "private" or r[0]["k"] == "trait"):
                return r
        return None

    def family(self, k, kind, name):
        """같이 바뀌어야 하는 정의 묶음 — 위로 처음 정한 곳들, 그 아래 재정의 전부, 거기서 만나는 다른 인터페이스까지."""
        r = self.find(k, kind, name)
        if not r:
            return []
        if r[1]["v"] == "private" or kind == "m" and name.lower() == "__construct":
            return [r]
        done, out, q = set(), [], [self.key(r[0])]
        while q:
            x = q.pop()
            if x in done:
                continue
            done.add(x)
            o = self.own(x, kind, name)
            if not o or o[1]["v"] == "private" and o[0]["k"] != "trait":
                continue
            out.append(o)
            around = {x} | set(self.downs(x))
            for y in list(around):
                around |= set(self.ups(y))
            q += [y for y in around if y not in done and self.own(y, kind, name)]
        return sorted(out, key=lambda o: (o[0]["file"], o[1]["l"]))

    def known(self, k):
        """위쪽에 이 색인이 모르는 클래스가 있나 — 없으면 「없다」 고 말할 수 있다."""
        return k in self.cls and all(x in self.cls for x in self.ups(k))

    # ------------------------------------------------------ 자리
    def lines(self, f):
        with open(os.path.join(self.root, f), "rb") as h:
            b = h.read()
        b, enc = utf8(b), "utf-8"
        if b.startswith(b"\xef\xbb\xbf"):                     # BOM 은 첫 줄 칸에서 뺀다
            b = b[3:]
        return b.split(b"\n"), enc

    def col(self, ls, enc, line, c):
        """바이트 칸 → 편집기 칸(UTF-16, 1부터)."""
        b = ls[line - 1] if 0 < line <= len(ls) else b""
        return len(b[:c].decode(enc, "replace").encode("utf-16-le")) // 2 + 1

    def place(self, c, m=None):
        """화면용 자리 {name, kind, path, line, col, cls, vendor}."""
        x = m or c
        o = {"cls": c["n"] or "(이름 없는 클래스)", "ck": c["k"], "abs": bool((m or c).get("a")), "line": x["l"], "col": 1, "path": c["file"], "lib": c["file"] == BUILTIN or vendor(c["file"])}
        if m:
            o.update(name=m["n"], vis=m["v"], st=bool(m.get("s")))
            if "g" in m:
                o["sig"] = sig(m)
        if c["file"] != BUILTIN:
            try:
                ls, enc = self.lines(c["file"])
                o["col"] = self.col(ls, enc, x["l"], x["c"]) + (1 if m and "t" in m else 0)
            except OSError:
                pass
        return o

    def at(self, path, line, text=None):
        """그 줄의 정의 — 언어 서버가 준 정의 자리를 우리 색인의 것으로."""
        d = self.f.get(path)
        for c in (d[1].get("cls") or []) if d else []:
            for kind in "mpq":
                for m in c[kind]:
                    if m["l"] == line:
                        return {"cls": self.key(c), "kind": kind, "name": m["n"]}
            if c["l"] == line:
                return {"cls": self.key(c), "kind": "c", "name": c["n"]}
        for m in (d[1].get("fns") or []) if d else []:
            if m["l"] == line:
                return {"cls": "", "kind": "f", "name": m["n"]}
        return None

    def encl(self, path, line, cls_only=False):
        """그 줄을 둘러싼 메서드(함수) 또는 클래스."""
        d = self.f.get(path)
        best = None
        for c in (d[1].get("cls") or []) if d else []:
            if c["l"] <= line <= max(c["e"], c["l"]) and (not best or c["l"] > best["l"]):
                best = c
        if best and not cls_only:
            for m in best["m"]:
                if m["h"] <= line <= m["e"]:
                    return {"cls": self.key(best), "kind": "m", "name": m["n"]}
        if best:
            return {"cls": self.key(best), "kind": "c", "name": best["n"]}
        for m in (d[1].get("fns") or []) if d and not cls_only else []:
            if m["h"] <= line <= m["e"]:
                return {"cls": "", "kind": "f", "name": m["n"]}
        return None

    def occ(self, names, files=None, texts=None):
        """이름이 나오는 자리 — {파일: [[종류, 줄, 칸(편집기), 길이, 받는 쪽, 클래스, 함수, …]]}. 색인의 낱말 목록으로 먼저 거른다.
        names 가 {파일: 이름들} 이면 파일마다 다른 이름을 찾는다(한꺼번에 많이 물을 때 — phpdead)."""
        per = names if isinstance(names, dict) else None
        ws = [] if per else sorted({n.lower() for n in names})
        # 12-19 F12 를 같은 파일에서 거듭 누르면 같은 글을 매번 php 로 다시 읽었다(665KB 몰 소스 0.24초) — 글이 같으면 지난 답을 쓴다
        mk = None
        if not per and texts and files and len(files) == 1 and files[0] in texts:
            mk = (files[0], hashlib.sha1(texts[files[0]].encode("utf-8", "replace")).hexdigest(), tuple(ws), self.gen)
            memo = getattr(self, "_occ_memo", None)
            if memo is None:
                memo = self._occ_memo = {}
            if mk in memo:
                return json.loads(memo[mk])
        if mk:
            out = self._occ(per, ws, files, texts)
            if len(self._occ_memo) >= 6:
                self._occ_memo.pop(next(iter(self._occ_memo)))
            self._occ_memo[mk] = json.dumps(out)
            return out
        return self._occ(per, ws, files, texts)

    def _occ(self, per, ws, files, texts):
        files = list(per) if per else files
        fs = [f for f in (files or self.f) if f != BUILTIN and f in self.f and any(" %s " % w in self.f[f][1].get("names", "") for w in ws)] if files is None else [f for f in files if f in self.f]
        rq = []
        for f in fs:
            if texts and f in texts:
                rq.append({"s": base64.b64encode(texts[f].encode("utf-8")).decode(), "w": ws, "n": f})
            else:
                rq.append({"f": os.path.join(self.root, f), "w": sorted(per[f]) if per else ws, "n": f})
        out = {}
        for f, v in zip(fs, _run(rq, self.store) if rq else []):
            if not isinstance(v, list) or not v:
                continue
            if texts and f in texts:
                ls, enc, bom = texts[f].encode("utf-8").split(b"\n"), "utf-8", 0
            else:
                ls, enc = self.lines(f)
                with open(os.path.join(self.root, f), "rb") as h:
                    bom = 3 if h.read(3) == b"\xef\xbb\xbf" else 0
            for o in v:
                c = o[2] - (bom if o[1] == 1 else 0)
                o[2] = self.col(ls, enc, o[1], c)
                o[3] = self.col(ls, enc, o[1], c + o[3]) - o[2]   # 길이도 바이트 → 편집기 칸(한글 이름)
            out[f] = v
        return out


def vendor(f):
    return f.startswith("vendor/") or "/vendor/" in f


MOCK_FN = {"createmock", "createstub", "createpartialmock", "createconfiguredmock", "createtestproxy", "getmockforabstractclass", "getmockfortrait", "getmockbuilder", "mock", "spy", "partialmock", "namedmock", "instancemock"}


def mock_of(e):
    """시험 대역 식 → 대역이 흉내 내는 클래스 이름 · 모르면 ''. $m->expects(…)->method('x') 처럼 이어 부른 것은 앞으로 거슬러 간다."""
    for _ in range(12):
        if not isinstance(e, list) or not e:
            return ""
        if e[0] == "V" and len(e) > 1:
            e = e[1]
            continue
        if e[0] == "R" and len(e) > 2:
            a = e[3] if len(e) > 3 else None
            if str(e[2]).lower() in MOCK_FN and isinstance(a, list) and len(a) > 1 and a[0] == "K" and isinstance(a[1], list) and a[1][:1] == ["C"] and len(a[1]) > 1:
                return str(a[1][1])
            e = e[1]
            continue
        return ""
    return ""


def short(t):
    return re.sub(r"\\?(?:\w+\\)+(\w+)", r"\1", t or "").replace("\\", "")


def sig(m):
    ps = []
    for g in m["g"]:
        ps.append("%s%s%s$%s%s" % (short(g[0]) + " " if g[0] else "", "&" if g[3] else "", "..." if g[4] else "", g[1], " = " + g[2] if g[2] is not None else ""))
    return "(%s)%s" % (", ".join(ps), ": " + short(m["r"]) if m["r"] else "")


class Php:
    """폴더마다 색인 하나 — 화면 요청을 받는다."""

    def __init__(self, store, log):
        self.store, self.log, self.ix = store, log, {}
        self.lock = threading.Lock()

    def index(self, root):
        with self.lock:
            x = self.ix.get(root)
            if not x:
                if len(self.ix) >= 4:                         # 메모리 — 오래 안 쓴 것부터 내린다
                    self.ix.pop(min(self.ix, key=lambda k: self.ix[k].t))
                x = self.ix[root] = Index(root, self.store)
        return x

    def warm(self, root):
        """뒤에서 만들기 시작 — {state, files, cls}."""
        x = self.index(root)
        if x.state == "new" and php_exe():
            def go():
                t = time.time()
                try:
                    x.refresh()
                    self.log("[작업대] PHP 색인 파일 %d · 클래스 %d · %.1f초" % (len(x.f) - 1, len(x.cls), time.time() - t))
                except Exception as e:  # noqa: BLE001
                    x.state = "new"
                    self.log("[작업대] PHP 색인 안 됨 — %s" % e)
            threading.Thread(target=go, daemon=True, name="php-index").start()
        return {"php": bool(php_exe()), "state": x.state, "files": max(0, len(x.f) - 1), "cls": len(x.cls)}

    @staticmethod
    def _sym(x, d):
        """화면이 준 것 → {cls, kind, name}. def: 언어 서버 정의 자리 {path, line}."""
        s = d.get("sym")
        if isinstance(s, dict) and s.get("kind") in ("c", "m", "p", "q", "f"):
            return {"cls": str(s.get("cls") or ""), "kind": s["kind"], "name": str(s.get("name") or "")}
        df, en = d.get("def") or {}, d.get("encl") or {}
        r = x.at(str(df.get("path") or ""), int(df.get("line") or 0)) if df else x.encl(str(en.get("path") or ""), int(en.get("line") or 0), bool(d.get("cls"))) if en else None
        if not r:
            raise ValueError("색인에서 그 이름을 찾지 못했습니다 — 저장한 뒤 다시 해 보세요")
        return r

    def sym(self, root, d):
        """커서 밑 이름 → {sym, defs} — 저장 안 한 글(text)도 본다. 타입을 모르면 sym 이 없고 화면이 언어 서버에 묻는다."""
        x = self.index(root)
        if x.state == "on":                                   # 12-19 F12 — 큰 폴더는 다시 훑고 잇기만 1~4초. 지금 색인으로 바로 답하고 새로 고침은 뒤에서(지금 파일은 text 로 늘 최신)
            if time.time() - x.t >= 30 and not getattr(x, "bg", None):
                def bg():
                    try:
                        x.refresh()
                    except Exception:  # noqa: BLE001
                        pass
                    finally:
                        x.bg = None
                x.bg = threading.Thread(target=bg, daemon=True, name="php-index-bg")
                x.bg.start()
        else:
            x.refresh()
        path, line, col, word = str(d.get("path") or ""), int(d.get("line") or 0), int(d.get("col") or 0), str(d.get("word") or "").lstrip("$")
        text = d.get("text")
        for o in x.occ([word], [path], {path: text} if isinstance(text, str) else None).get(path) or []:
            k, ln, c, n, recv, cls, _fn = o[:7]
            if ln != line or not c - 1 <= col <= c + n:
                continue
            ck = low(cls)
            if cls.startswith("@"):                            # 이름 없는 클래스 — 열쇠에 파일이 든다
                ck = "@%s:%s" % (path, cls[1:])
            s = None
            if k in ("dm", "dp", "dk") or k == "v" and len(o) > 7 and o[7]:
                s = {"cls": ck, "kind": {"dm": "m", "dk": "q"}.get(k, "p"), "name": word}
            elif k in ("dc", "c", "u"):
                s = {"cls": low(recv), "kind": "c", "name": recv} if low(recv) in x.cls else {"cls": "", "kind": "f", "name": recv} if k == "u" and low(recv) in x.fns else None
            elif k in ("f", "df"):
                nm = recv or next((m["n"] for ms in x.fns.values() for m in ms if m["file"] == path and m["n"].split("\\")[-1].lower() == word.lower()), word)
                s = {"cls": "", "kind": "f", "name": nm if low(nm) in x.fns else word} if low(nm) in x.fns or word.lower() in x.fns else None
            elif k in ("m", "sm", "cb", "p", "sp", "sc"):
                kind = {"p": "p", "sp": "p", "sc": "q"}.get(k, "m")
                for t in x.type_of(recv):
                    r = x.find(t, kind, word)
                    if r:
                        s = {"cls": x.key(r[0]), "kind": kind, "name": r[1]["n"]}
                        break
                r = None if s else x.elo_name(recv, kind, word)  # Laravel — ->active() 는 scopeActive
                if r:
                    s = {"cls": x.key(r[0]), "kind": "m", "name": r[1]["n"]}
            if s:
                return {"sym": s, "at": self._rank(x, path, text, self._where(x, s))}
            return {"sym": None, "k": k}
        return {"sym": None, "k": ""}

    INC_RX = re.compile(r"""\b(?:include|require)(?:_once)?\s*\(?\s*[^;]*?["']([^"';]+\.(?:php|inc|phtml|module))["']""", re.I)

    @classmethod
    def _rank(cls, x, path, text, at):
        """12-19 같은 이름 정의가 여럿(옛 몰 소스는 파일마다 setResult 따위를 따로 둔다) — 이 파일 → include 한 파일 → 같은 폴더 → 나머지.
        이 파일·include 한 파일에 있으면 그것만 준다(PhpStorm 도 그 범위를 먼저 본다)."""
        if len(at) < 2:
            return at
        mine = [a for a in at if a["path"] == path]
        if mine:
            return mine
        if not isinstance(text, str):
            try:
                text = b"\n".join(x.lines(path)[0]).decode("utf-8", "replace")
            except Exception:  # noqa: BLE001
                text = ""
        inc = {m.group(1).replace("\\", "/").rsplit("/", 1)[-1].lower() for m in cls.INC_RX.finditer(text or "")}
        got = [a for a in at if a["path"].rsplit("/", 1)[-1].lower() in inc]
        if got:
            return got
        d = path.rsplit("/", 1)[0] if "/" in path else ""
        return sorted(at, key=lambda a: (a.get("lib", False), (a["path"].rsplit("/", 1)[0] if "/" in a["path"] else "") != d, a["path"]))

    @staticmethod
    def _where(x, s):
        if s["kind"] == "f":
            return [{"path": m["file"], "line": m["l"], "col": 1, "name": m["n"], "cls": "", "lib": m["file"] == BUILTIN or vendor(m["file"])} for m in x.fns.get(low(s["name"]), [])]
        if s["kind"] == "c":
            return [x.place(c) for c in x.cls.get(low(s["cls"]), [])]
        r = x.find(low(s["cls"]), s["kind"], s["name"])
        return [x.place(*r)] if r else []

    def taken(self, root, d):
        """새 이름이 이미 쓰이나 — 같은 묶음의 클래스들(위아래 포함)이나 같은 네임스페이스에서."""
        x = self.index(root).refresh()
        s, n = self._sym(x, d), str(d.get("name") or "")
        if s["kind"] == "c":
            k = low(s["cls"])
            return {"list": [x.place(c) for c in x.cls.get((k.rsplit("\\", 1)[0] + "\\" if "\\" in k else "") + n.lower(), [])]}
        if s["kind"] == "f":
            k = low(s["name"])
            return {"list": self._where(x, {"kind": "f", "name": (k.rsplit("\\", 1)[0] + "\\" if "\\" in k else "") + n})}
        out = {}
        for c, _m in x.family(low(s["cls"]), s["kind"], s["name"]):
            for k in [x.key(c)] + x.ups(x.key(c)) + x.downs(x.key(c)):
                o = x.own(k, s["kind"], n)
                if o:
                    out[k] = x.place(*o)
        return {"list": list(out.values())[:10]}

    def callers(self, root, d):
        """누가 부르나 — 부르는 함수마다 묶어서. sure: 타입까지 맞음 / 아니면 이름만 같음."""
        u = self.uses(root, d)
        x, g = self.index(root), {}
        for o in u["list"]:
            if o["decl"] or o["k"] in ("u", "s", "d", "na", "mk") or o["st"] == "text":
                continue
            k = (o["path"], o["c"], o["fn"])
            e = g.setdefault(k, {"path": o["path"], "cls": o["c"], "fn": o["fn"], "lib": o["lib"], "sure": False, "at": []})
            e["sure"] = e["sure"] or o["st"] == "sure"
            e["at"].append({"line": o["line"], "col": o["col"], "text": o["text"].strip()[:200], "sure": o["st"] == "sure"})
        for (path, cls, fn), e in g.items():
            if not fn:
                continue
            ck = "@%s:%s" % (path, cls[1:]) if cls.startswith("@") else low(cls)
            if cls and x.own(ck, "m", fn):
                e["sym"] = {"cls": ck, "kind": "m", "name": fn}
            elif not cls:
                m = next((m for m in (x.f[path][1].get("fns") or []) if m["n"].split("\\")[-1] == fn), None)
                if m:
                    e["sym"] = {"cls": "", "kind": "f", "name": m["n"]}
        return {"sym": u["sym"], "me": (self._where(x, u["sym"]) or [None])[0], "list": sorted(g.values(), key=lambda e: (not e["sure"], e["lib"], e["path"]))[:500]}

    def callees(self, root, d):
        """이 함수가 무엇을 부르나 — 몸통의 부르는 자리를 차례대로."""
        x = self.index(root).refresh()
        s = self._sym(x, d)
        if s["kind"] == "f":
            ms = x.fns.get(low(s["name"])) or []
            f, m = (ms[0]["file"], ms[0]) if ms else ("", None)
        else:
            r = x.find(low(s["cls"]), "m", s["name"])
            f, m = (r[0]["file"], r[1]) if r else ("", None)
        if not m or f == BUILTIN:
            return {"sym": s, "list": []}
        ls, enc = x.lines(f)
        body = b"\n".join(ls[m["l"] - 1:m.get("e") or m["l"]]).decode(enc, "replace")
        names = sorted(set(re.findall(r"([A-Za-z_]\w*)\s*\(", body)) - {"function", "fn", "if", "while", "for", "foreach", "switch", "array", "isset", "empty", "list", "match", "catch", "return", "use", "elseif", "echo", "exit", "die", "unset"})
        out = []
        for o in (x.occ(names, [f]) if names else {}).get(f) or []:
            k, ln, col, n, recv = o[:5]
            if not m["l"] < ln <= (m.get("e") or 0) or k not in ("m", "sm", "f", "c"):
                continue
            t = ls[ln - 1].decode(enc, "replace")
            nm = t.encode("utf-16-le")[(col - 1) * 2:(col - 1 + n) * 2].decode("utf-16-le", "replace")
            if k == "c" and not re.search(r"\bnew\s+[\w\\]*$", t[:col - 1]):
                continue
            q = None
            if k in ("m", "sm"):
                for ty in x.type_of(recv):
                    r = x.find(ty, "m", nm)
                    if r:
                        q = {"cls": x.key(r[0]), "kind": "m", "name": r[1]["n"]}
                        break
            elif k == "f":
                q = next(({"cls": "", "kind": "f", "name": z} for z in (recv, nm) if low(z) in x.fns), None)
            elif low(recv) in x.cls:
                r = x.find(low(recv), "m", "__construct")
                q = {"cls": x.key(r[0]), "kind": "m", "name": "__construct"} if r else {"cls": low(recv), "kind": "c", "name": recv}
            if q and q["kind"] == "f" and x.fns[low(q["name"])][0]["file"] == BUILTIN:
                continue                                       # php 내장 함수는 빼고
            w = (self._where(x, q) or [None])[0] if q else None
            out.append({"name": nm, "line": ln, "path": f, "text": t.strip()[:200], "sym": q, "to": w, "new": k == "c"})
        return {"sym": s, "list": sorted(out, key=lambda o: o["line"])[:500]}

    def impl(self, root, d):
        """구현·재정의 — 클래스면 아래 클래스, 메서드면 아래에서 다시 적은 곳(추상 빼고), 위쪽 정의는 up."""
        x = self.index(root).refresh()
        s = self._sym(x, d)
        if s["kind"] == "c":
            return {"sym": s, "list": [x.place(x.cls[k][0]) for k in x.downs(low(s["cls"]))][:500], "up": [x.place(x.cls[k][0]) for k in x.ups(low(s["cls"])) if k in x.cls][:200]}
        if s["kind"] == "f":
            return {"sym": s, "list": [], "up": []}
        k = low(s["cls"])
        dn, up = [], []
        for y in x.downs(k):
            o = x.own(y, s["kind"], s["name"])
            if o:
                dn.append(x.place(*o))
        for y in x.ups(k):
            o = x.own(y, s["kind"], s["name"])
            if o and o[1]["v"] != "private":
                up.append(x.place(*o))
        return {"sym": s, "list": dn[:500], "up": up[:200]}

    def lens(self, root, path):
        """그 파일의 정의마다 [줄, 위 개수, 아래 개수, 종류] — 줄 옆 표시용."""
        x = self.index(root).refresh()
        out = []
        for c in (x.f.get(path) or [0, {}])[1].get("cls") or []:
            k = x.key(c)
            dn, up = x.downs(k), x.ups(k)
            if dn:
                out.append({"line": c["l"], "kind": "c", "cls": k, "name": c["n"], "up": 0, "down": len(dn)})
            for m in c["m"]:
                if m["v"] == "private" or m["n"].lower() == "__construct":
                    continue
                u = sum(1 for y in up if (x.own(y, "m", m["n"]) or (0, {"v": "private"}))[1]["v"] != "private")
                w = sum(1 for y in dn if x.own(y, "m", m["n"]))
                if u or w:
                    out.append({"line": m["l"], "kind": "m", "cls": k, "name": m["n"], "up": u, "down": w, "abs": bool(m["a"]) or c["k"] == "interface"})
        return {"list": out}

    def tree(self, root, d):
        """클래스 계층 — 위·아래 나무."""
        x = self.index(root).refresh()
        s = self._sym(x, d)
        k0 = low(s["cls"]) if s["kind"] != "f" else ""
        if k0 not in x.cls:
            raise ValueError("클래스 이름 위나 클래스 안에서 불러 주세요")

        def node(k):
            c = x.cls.get(k)
            return dict(x.place(c[0]), key=k) if c else {"cls": k, "ck": "?", "path": "", "line": 0, "lib": True, "key": k}

        def up(k, seen):
            c = (x.cls.get(k) or [None])[0]
            return [dict(node(low(p)), how=h, kids=up(low(p), seen | {k})) for h, ps in (("extends", c["x"]), ("implements", c["i"]), ("use", c["t"])) for p in ps if low(p) not in seen] if c else []
        left = [600]

        def down(k, seen):
            out = []
            for p in sorted(x.kids.get(k, ())):
                if p in seen or left[0] <= 0:
                    continue
                left[0] -= 1
                out.append(dict(node(p), kids=down(p, seen | {k})))
            return out
        return {"me": node(k0), "up": up(k0, {k0}), "down": down(k0, {k0}), "total": len(x.downs(k0))}

    def uses(self, root, d):
        """그 이름이 쓰이는 자리 — 자리마다 st: sure(맞음) · ask(언어 서버에 물을 것) · text(글자만) / 아닌 것은 뺀다. fam: 같이 바뀔 정의들."""
        x = self.index(root).refresh()
        s = self._sym(x, d)
        kind, name = s["kind"], s["name"]
        base = name.split("\\")[-1]
        texts = {k: v for k, v in (d.get("texts") or {}).items() if isinstance(v, str)}
        fam = x.family(low(s["cls"]), kind, name) if kind in "mpq" else [(x.cls[low(s["cls"])][0], None)] if kind == "c" else []
        if kind == "f":
            fs = x.fns.get(low(name)) or []
            famk, decl = set(), {(m["file"], m["l"]) for m in fs}
        else:
            if not fam:
                raise ValueError("색인에서 그 정의를 찾지 못했습니다")
            famk, decl = {x.key(c) for c, _ in fam}, {(c["file"], (m or c)["l"]) for c, m in fam}
        # 가족 안 클래스에서 이 이름을 물려받는 모든 클래스 — 이 중 하나가 받는 쪽이면 맞음
        memo = {}

        def mine(k):
            if k not in memo:
                r = x.find(k, kind, name)
                if r:
                    memo[k] = x.key(r[0]) in famk and (r[0]["file"], r[1]["l"]) in decl
                else:                                          # 여기엔 없다 — 아래 클래스·__call·@mixin 으로 닿을 수 있으면 「아니다」 라고 하지 않는다
                    memo[k] = None
                    via = [mine(y) for y in x.behind(k)]       # @mixin · 파사드의 @see
                    memo[k] = True if any(via) else None if not x.known(k) or x.magic(k, kind) or any(x.own(y, kind, name) for y in x.downs(k)) else False
            return memo[k]

        def far(k):
            """적힌 타입대로면 닿을 수 없는가 — 그 클래스도 아래 클래스도 이 이름의 것이 다른 정의다."""
            if ("far", k) not in memo:
                via = x.behind(k)
                memo["far", k] = mine(k) is False and all(mine(y) is False for y in x.downs(k)) or bool(via) and mine(k) is None and all(mine(y) is False for y in via)
            return memo["far", k]
        target, out = low(s["cls"]) if kind == "c" else low(name), []
        want = {"m": {"m", "sm", "dm", "cb", "s", "d", "mk"}, "p": {"p", "sp", "dp", "v", "s", "d", "na", "mk"}, "q": {"sc", "dk", "s", "d", "mk"}, "c": {"c", "u", "dc", "s", "d", "f", "mk"}, "f": {"f", "df", "u", "s", "d", "mk"}}[kind]
        alt = x.elo_alias(low(s["cls"]), name) if kind == "m" else {}   # Laravel — 같은 것을 다른 모양으로 부르는 이름
        how = {a.lower(): h for a, h in alt.items()}
        for f, os_ in x.occ(list(dict.fromkeys([base] + list(alt))), None, texts).items():
            try:
                ls, enc = (texts[f].encode("utf-8").split(b"\n"), "utf-8") if f in texts else x.lines(f)
            except OSError:
                continue
            for o in os_:
                k, ln, col, n, recv, c, fn = o[:7]
                if k not in want and not (alt and k == "p"):
                    continue
                st, away, via = "", 0, ""
                line = (ls[ln - 1] if ln <= len(ls) else b"").decode(enc, "replace").rstrip("\r")
                got = line.encode("utf-16-le")[(col - 1) * 2:(col - 1 + n) * 2].decode("utf-16-le", "replace")
                if kind in "pq" and got != base:                # 속성·상수는 대소문자를 가린다
                    continue
                if alt and (k == "p" or got.lower() != base.lower()):
                    via = how.get(got.lower(), "")
                    if not via or k not in (("m", "sm") if via == "scope" else ("p",)):
                        continue
                    ks, all_ = x.elo_models(recv, via)
                    rs = [mine(t) and not x.find(t, "m" if via == "scope" else "p", got) for t in ks]
                    st = "sure" if any(rs) else "ask"
                    away = int(st == "ask" and all_ and bool(x.type_of(recv)))
                elif k in ("dm", "dp", "dk"):
                    st = "sure" if (f, ln) in decl else ""
                elif k == "df":
                    st = "sure" if (f, ln) in decl else ""
                elif k == "dc":
                    st = "sure" if low(recv) == target else ""
                elif k == "v":
                    ok = kind == "p" and len(o) > 7 and o[7] and (f, ln) in decl
                    st = "sure" if ok else ""                   # 생성자 승격 속성의 선언 — 그 안의 변수는 아래에서
                    if not ok and kind == "p" and fn == "__construct" and low(c) in famk and any(m.get("o") and (cc["file"] == f) for cc, m in fam):
                        st = "sure"
                elif k == "u":
                    st = "sure" if kind in "cf" and low(recv) == target else ""
                elif k == "c":
                    st = "sure" if low(recv) == target else ""
                elif k == "f":
                    if kind == "f":
                        st = "sure" if low(recv) == target or (low(recv) not in x.fns and low(recv).split("\\")[-1] == target) else ""
                elif k == "mk":                                 # 시험 대역의 ->method('이름') — 대역이 우리 가족 클래스면 맞음(PhpStorm·PHPStan 도 createMock(X::class) 를 X 로 본다)
                    t = mock_of(recv) if kind == "m" else ""
                    st = "sure" if t and mine(low(t)) else "text"
                elif k in ("s", "d"):
                    st = "text"
                    if k == "d":
                        if kind == "c":
                            st = "sure" if low(recv) == target else "text"
                        elif len(o) > 7 and o[7]:
                            r = mine(low(o[7]))
                            st = "sure" if r else "text" if r is None else ""
                elif k == "na":
                    st = "text" if any(m.get("o") for _c, m in fam) else ""
                else:
                    ts = x.type_of(recv) if recv else []
                    rs = [mine(t) for t in ts]
                    st = "sure" if any(rs) else "" if ts and all(r is False for r in rs) and recv[0] in "CU" else "ask"
                    away = int(st == "ask" and bool(ts) and all(far(t) for t in ts))
                    if k == "cb" and st == "ask":
                        st = "text"
                if st:
                    out.append({"path": f, "line": ln, "col": col, "len": n, "k": k, "st": st, "in": ("%s::%s" % (c, fn) if c and fn else c or fn), "fn": fn, "c": c, "text": line[:400], "lib": vendor(f), "decl": k[0] == "d" and len(k) > 1, "got": got, "far": away, "via": via})
        return {"sym": s, "base": base, "fam": [x.place(c, m) for c, m in fam] if kind != "f" else [{"path": m["file"], "line": m["l"], "name": m["n"], "cls": "", "lib": m["file"] == BUILTIN or vendor(m["file"])} for m in fs],
                "list": out[:20000], "more": len(out) > 20000}
