/* KODRIXA code generator: maps a natural-language description to an IR program.
   Variability comes from task detection + extracted parameters + hash-derived defaults
   + modifiers + target language. Never a single fixed example. */
window.KX = window.KX || {};
(function (K) {
  'use strict';
  const { S, lit, id, bin, call, method, list, index, emitProgram } = K.synth;
  const hash = (s) => { let h = 5381; for (let i = 0; i < s.length; i++) h = ((h << 5) + h + s.charCodeAt(i)) >>> 0; return h; };
  // Lowercase + strip diacritics so free-form requests match in any spelling
  // ("compte à rebours" === "compte a rebours", "trié" === "trie").
  const norm = (s) => String(s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');

  function extract(desc) {
    const t = norm(desc);
    const nums = (t.match(/\d+/g) || []).map(Number);
    const nameM = /(?:called|named|appelee?|nommee?)\s+([a-z_]\w*)/.exec(t) || /(?:function|fonction)\s+(?!called\b|named\b|appelee?\b|nommee?\b)([a-z_]\w*)/.exec(t);
    // Capture the user's ACTUAL numbers. A greedy, structured sequence (a number followed by
    // one-or-more separator/number pairs) grabs the whole list. The previous lazy [\d\s,]+?
    // stopped at the first digit, failed the length check and silently used hash defaults —
    // ignoring the request. Prefer a list introduced by list/array/numbers/values, then any run.
    const seq = '-?\\d+(?:\\.\\d+)?(?:(?:\\s*,\\s*|\\s+)(?:(?:and|et)\\s+)?-?\\d+(?:\\.\\d+)?)+';
    let raw = null;
    const anchored = new RegExp('(?:list|array|numbers|values|liste|tableau|nombres|valeurs)\\s*(?:of|de|:|=)?\\s*\\[?\\s*(' + seq + ')').exec(t);
    if (anchored) raw = anchored[1];
    else { const loose = new RegExp('(?:\\[\\s*)?(' + seq + ')(?:\\s*\\])?').exec(t); if (loose) raw = loose[1]; }
    let items = null;
    if (raw) { const parsed = (raw.match(/-?\d+(?:\.\d+)?/g) || []).map(Number); if (parsed.length >= 2 && parsed.every((n) => Number.isFinite(n))) items = parsed; }
    const h = hash(t);
    const quotedM = /"([^"\n]{1,120})"|«\s*([^»\n]{1,120})\s*»/.exec(String(desc));
    const rangeM = /(?:(?:from|between|de|entre)\s+(\d+)\s+(?:to|and|until|through|a|et|jusqu'?(?:a|au))|(\d+)\s+(?:to|through|jusqu'?a))\s+(\d+)/.exec(t);
    return {
      text: t,
      quoted: quotedM ? (quotedM[1] || quotedM[2]).trim() : null,
      numbers: (t.match(/-?\d+(?:\.\d+)?/g) || []).map(Number),
      range: rangeM ? [Number(rangeM[1] || rangeM[2]), Number(rangeM[3])] : null,
      given: items,
      hasList: /list|array|numbers|values|liste|tableau|nombres|valeurs/.test(t),
      isText: /\b(string|word|text|sentence|chaine|mot|phrase|texte)\b|["«]/.test(t),
      count: nums.length ? Math.min(Math.max(nums[0], 1), 200) : 5 + (h % 12),
      value: nums.length ? nums[0] : 10 + (h % 90),
      fname: nameM ? nameM[1] : null,
      items: items || [3 + (h % 5), 1 + (h % 9), 7 + (h % 4), 2 + (h % 6), 9 + (h % 3)],
      wantsComments: /comment|documented|explain|documente|expliqu/.test(t),
      wantsFunction: /as a function|into a function|wrap.*function|reusable function|function named|called\s+\w+|en fonction|une fonction|fonction\s+(?:nommee?|appelee?)|nommee?\s+\w+|appelee?\s+\w+/.test(t),
      wantsRecursive: /recursi/.test(t),
      h
    };
  }

  /* Correct or refuse: a builder returns refuse(reason) instead of guessing. */
  const refuse = (reason) => ({ refuse: reason });
  const BIG_INT = ['python', 'ruby'];
  const DECIMAL_OK = ['python', 'ruby', 'javascript', 'typescript', 'php'];
  /* Largest n for which n! / the first n Fibonacci numbers stay exact in the emitted types. */
  const maxFactorial = (l) => BIG_INT.includes(l) ? 1000 : ['go', 'swift', 'php'].includes(l) ? 20 : ['javascript', 'typescript'].includes(l) ? 18 : 12;
  const maxFibonacci = (l) => BIG_INT.includes(l) ? 200 : ['go', 'swift', 'php'].includes(l) ? 91 : ['javascript', 'typescript'].includes(l) ? 77 : 45;
  function listProblem(p, l) {
    if (p.isText) return 'The local engine only works on lists of numbers, not on text.';
    if (p.given) {
      if (p.given.length !== p.numbers.length) return 'Could not tell which numbers form the list. Write only the list, for example: 4, 8, 15.';
      if (!DECIMAL_OK.includes(l) && p.given.some((n) => !Number.isInteger(n))) return 'Decimal numbers are not supported for this language in local mode.';
      if (!BIG_INT.includes(l) && p.given.reduce((a, n) => a + Math.abs(n), 0) > 2147483647) return 'These numbers are too large for this language in local mode.';
      return null;
    }
    if (p.numbers.length) return 'Could not tell which numbers form the list. Write them like: 4, 8, 15.';
    if (!p.hasList) return 'Give the numbers to work on, for example: 4, 8, 15.';
    return null;
  }

  const T = [];
  const task = (id, label, keywords, build, opts) => T.push(Object.assign({ id, label, keywords, build }, opts || {}));

  task('countdown', 'Countdown timer', ['countdown', 'count down', 'timer', 'stopwatch', 'compte a rebours', 'decompte', 'minuteur', 'chronometre'], (l, p) => {
    const [from, to] = p.range || [p.numbers.length ? p.numbers[0] : p.count, 1];
    if (p.numbers.length > (p.range ? 2 : 1) || !Number.isInteger(from) || !Number.isInteger(to) || to < 0 || from < to || from - to > 10000) {
      return refuse('Give one start value, or "from 10 to 5" (whole numbers, at most 10000 steps).');
    }
    return [
      S.comment('Count down from ' + from + ' to ' + to),
      S.for('i', lit(from), lit(to - 1), -1, [S.print(id('i'))]),
      S.print(lit('Lift off!'))
    ];
  });
  task('countup', 'Counting loop', ['count to', 'count up', 'counting', 'count from', 'compter', 'compte de', 'compte jusqu'], (l, p) => {
    const [from, to] = p.range || [1, p.numbers.length ? p.numbers[0] : p.count];
    const openStart = !p.range && p.numbers.length && /\bfrom\b|\ba partir\b|\bdepuis\b/.test(p.text);
    if (openStart || p.numbers.length > (p.range ? 2 : 1) || !Number.isInteger(from) || !Number.isInteger(to) || from < 0 || to < from || to - from > 10000) {
      return refuse('Give an end value, or "from 5 to 10" (whole numbers, at most 10000 steps).');
    }
    return [
      S.comment('Count from ' + from + ' up to ' + to),
      S.for('i', lit(from), lit(to + 1), 1, [S.print(id('i'))]),
      S.print(lit('Done counting.'))
    ];
  });
  task('fibonacci', 'Fibonacci sequence', ['fibonacci', 'fib', 'sequence', 'series'], (l, p) => {
    if (p.count < (p.numbers[0] || 0) || p.count > maxFibonacci(l)) return refuse('In this language the local engine is exact only up to ' + maxFibonacci(l) + ' Fibonacci numbers.');
    if (p.wantsRecursive) return [
      S.func('fib', [{ name: 'n', type: 'int' }], [
        S.if(bin('<', id('n'), lit(2)), [S.ret(id('n'))]),
        S.ret(bin('+', call('fib', [bin('-', id('n'), lit(1))]), call('fib', [bin('-', id('n'), lit(2))])))
      ], 'int'),
      S.for('i', lit(0), lit(p.count), 1, [S.print(call('fib', [id('i')]))])
    ];
    return [
      S.comment('First ' + p.count + ' Fibonacci numbers'),
      S.assign('a', lit(0), 'int'), S.assign('b', lit(1), 'int'),
      S.for('i', lit(0), lit(p.count), 1, [
        S.print(id('a')),
        S.assign('next_value', bin('+', id('a'), id('b')), 'int'),
        S.assign('a', id('b'), 'int'), S.assign('b', id('next_value'), 'int')
      ])
    ];
  });
  task('factorial', 'Factorial', ['factorial', 'fact', 'factorielle', 'factoriel'], (l, p) => {
    if (p.value > maxFactorial(l) || p.numbers.some((n) => n < 0 || !Number.isInteger(n))) return refuse('In this language the local engine computes factorials exactly for whole numbers from 0 to ' + maxFactorial(l) + '.');
    if (p.wantsRecursive) return [
      S.func('fact', [{ name: 'n', type: 'int' }], [
        S.if(bin('<=', id('n'), lit(1)), [S.ret(lit(1))]),
        S.ret(bin('*', id('n'), call('fact', [bin('-', id('n'), lit(1))])))
      ], 'int'),
      S.print(lit(p.value + '! ='), call('fact', [lit(p.value)]))
    ];
    return [
      S.assign('result', lit(1), 'int'),
      S.for('i', lit(2), lit(Math.max(p.value + 1, 2)), 1, [S.assign('result', bin('*', id('result'), id('i')), 'int')]),
      S.print(lit(p.value + '! ='), id('result'))
    ];
  });
  task('primes', 'Prime numbers', ['prime', 'primes', 'nombre premier', 'nombres premiers'], (l, p) => {
    const test = () => S.for('d', lit(2), id('n'), 1, [
      S.if(bin('===', bin('%', id('n'), id('d')), lit(0)), [S.assign('is_prime', lit(0), 'int')])
    ]);
    const single = !p.range && p.numbers.length === 1 && !/up to|under|below|until|first|primes|premiers|jusqu|inferieur/.test(p.text);
    if (p.numbers.some((n) => n < 0 || !Number.isInteger(n) || n > 10000) || p.numbers.length > (p.range ? 2 : 1)) {
      return refuse('The local engine checks or lists primes using whole numbers up to 10000.');
    }
    if (single) {
      const n = p.numbers[0];
      if (n < 2) return [S.print(lit(n + ' is not prime'))];
      return [
        S.comment('Check whether ' + n + ' is prime'),
        S.assign('n', lit(n), 'int'), S.assign('is_prime', lit(1), 'int'),
        test(),
        S.if(bin('===', id('is_prime'), lit(1)), [S.print(lit(n + ' is prime'))], [S.print(lit(n + ' is not prime'))])
      ];
    }
    const [lo, hi] = p.range || [2, p.numbers.length ? p.numbers[0] : p.count];
    const from = Math.max(lo, 2), to = Math.max(hi, 1);
    return [
      S.comment('Print primes from ' + from + ' to ' + to),
      S.for('n', lit(from), lit(Math.max(to + 1, from)), 1, [
        S.assign('is_prime', lit(1), 'int'),
        test(),
        S.if(bin('===', id('is_prime'), lit(1)), [S.print(id('n'))])
      ])
    ];
  });
  task('palindrome', 'Palindrome check', ['palindrome'], (l, p) => (p.isText || p.numbers.length !== 1 || !Number.isInteger(p.value) || p.value < 0 || p.value > 99999999)
    ? refuse('The local engine checks one whole number (up to 8 digits), for example: is 12321 a palindrome.')
    : [
    S.assign('n', lit(p.value), 'int'), S.assign('original', id('n'), 'int'), S.assign('rev', lit(0), 'int'),
    S.while(bin('>', id('n'), lit(0)), [
      S.assign('rev', bin('+', bin('*', id('rev'), lit(10)), bin('%', id('n'), lit(10))), 'int'),
      S.assign('n', bin('idiv', id('n'), lit(10)), 'int')
    ]),
    S.if(bin('===', id('original'), id('rev')), [S.print(lit('Palindrome'))], [S.print(lit('Not a palindrome'))])
  ]);
  task('reverse', 'Reverse a list', ['reverse', 'inverser', 'inverse', 'renverser'], (l, p) => listProblem(p, l) ? refuse(listProblem(p, l)) : [
    S.assign('data', list(p.items.map((n) => lit(n))), 'list'),
    S.method('data', 'reverse'),
    S.print(lit('Reversed:')), S.method('data', 'join')
  ]);
  task('sort', 'Sort a list', ['sort', 'ascending', 'ordering', 'order the', 'trier', 'trie ', 'tri ascendant', 'tri croissant', 'tri decroissant', 'ordonner', 'classer', 'ordre croissant', 'ordre decroissant'], (l, p) => listProblem(p, l) ? refuse(listProblem(p, l)) : [
    S.assign('data', list(p.items.map((n) => lit(n))), 'list'),
    S.method('data', 'sort'),
    S.print(lit('Sorted:')), S.method('data', 'join')
  ]);
  task('stats', 'List statistics', ['average', 'mean', 'sum', 'maximum', 'minimum', 'statistics', 'total', 'moyenne', 'somme', 'statistique'], (l, p) => {
    if (p.range) {
      const lo = Math.min(...p.range), hi = Math.max(...p.range);
      if (p.numbers.length !== 2 || hi > 10000 || !/sum|total|average|mean|somme|moyenne/.test(p.text) || /even|odd|pair|impair|prime|premier|square|carre/.test(p.text)) {
        return refuse('For a range, the local engine computes the sum and average of all whole numbers up to 10000.');
      }
      return [
        S.assign('total', lit(0), 'int'),
        S.for('i', lit(lo), lit(hi + 1), 1, [S.assign('total', bin('+', id('total'), id('i')), 'int')]),
        S.print(lit('Sum:'), id('total')),
        S.print(lit('Average:'), bin('fdiv', id('total'), lit(hi - lo + 1)))
      ];
    }
    const problem = listProblem(p, l);
    if (problem) return refuse(problem);
    return [
    S.assign('data', list(p.items.map((n) => lit(n))), 'list'),
    S.assign('total', lit(0), 'int'), S.assign('big', index(id('data'), lit(0)), 'int'), S.assign('small', index(id('data'), lit(0)), 'int'),
    S.foreach('x', id('data'), [
      S.assign('total', bin('+', id('total'), id('x')), 'int'),
      S.if(bin('>', id('x'), id('big')), [S.assign('big', id('x'), 'int')]),
      S.if(bin('<', id('x'), id('small')), [S.assign('small', id('x'), 'int')])
    ]),
    S.print(lit('Sum:'), id('total')),
    S.print(lit('Max:'), id('big'), lit('Min:'), id('small')),
    S.print(lit('Average:'), bin('fdiv', id('total'), call('len', [id('data')])))
    ];
  });
  task('evenodd', 'Even / odd filter', ['even', 'odd', 'filter', 'pair', 'impair', 'filtrer'], (l, p) => listProblem(p, l) ? refuse(listProblem(p, l)) : [
    S.assign('data', list(p.items.map((n) => lit(n))), 'list'),
    S.assign('evens', list([]), 'list'),
    S.foreach('x', id('data'), [
      S.if(bin('===', bin('%', id('x'), lit(2)), lit(0)), [S.method('evens', 'append', [id('x')])])
    ]),
    S.print(lit('Even values:')), S.method('evens', 'join')
  ]);
  task('multiplication', 'Multiplication table', ['multiplication', 'times table', 'table of', 'table de multiplication'], (l, p) => [
    S.comment(p.count + ' x ' + p.count + ' multiplication table'),
    S.for('i', lit(1), lit(p.count + 1), 1, [
      S.for('j', lit(1), lit(p.count + 1), 1, [S.print(bin('*', id('i'), id('j')))])
    ])
  ]);
  task('guess', 'Number guessing game', ['guess', 'game', 'devine', 'devinette', 'jeu'], (l, p) => [
    S.assign('secret', bin('+', call('rand', [lit(p.count)]), lit(1)), 'int'),
    S.assign('tries', lit(0), 'int'), S.assign('won', lit(0), 'int'),
    S.while(bin('===', id('won'), lit(0)), [
      S.input('guess', 'Your guess: '),
      S.assign('tries', bin('+', id('tries'), lit(1)), 'int'),
      S.if(bin('===', call('int', [id('guess')]), id('secret')), [S.assign('won', lit(1), 'int'), S.print(lit('Correct!'))],
        [S.if(bin('<', call('int', [id('guess')]), id('secret')), [S.print(lit('Too low'))], [S.print(lit('Too high'))])])
    ]),
    S.print(lit('Tries:'), id('tries'))
  ], { exclude: ['html', 'sql'] });
  task('temperature', 'Temperature converter', ['temperature', 'celsius', 'fahrenheit'], (l, p) => [
    S.func('c_to_f', [{ name: 'c', type: 'float' }], [S.ret(bin('+', bin('*', id('c'), lit(1.8, 'float')), lit(32, 'float')))], 'float'),
    S.print(lit(p.value + 'C ='), call('c_to_f', [lit(p.value, 'float')]), lit('F'))
  ]);
  task('greeting', 'Greeting', ['hello', 'greet', 'greeting', 'hi there', 'bonjour', 'salut', 'saluer', 'coucou'], (l, p) => p.quoted ? [S.print(lit(p.quoted))] : [
    S.assign('who', lit(p.fname ? p.fname : 'World'), 'str'),
    S.print(lit('Hello,'), id('who')),
    S.print(lit('Welcome to KODRIXA.'))
  ]);
  task('bmi', 'BMI calculator', ['bmi', 'body mass', 'imc', 'indice de masse', 'masse corporelle'], (l, p) => [
    S.assign('weight', lit(60 + (p.h % 30), 'float'), 'float'),
    S.assign('height', lit(1.7, 'float'), 'float'),
    S.assign('bmi', bin('/', id('weight'), bin('*', id('height'), id('height'))), 'float'),
    S.print(lit('BMI:'), id('bmi'))
  ]);
  task('todo', 'Simple list manager', ['todo', 'to-do', 'task list', 'checklist', 'manage', 'tache', 'liste de taches', 'a faire'], (l, p) => [
    S.assign('items', list([]), 'list'),
    S.method('items', 'append', [lit(p.value)]),
    S.method('items', 'append', [lit(p.value + 1)]),
    S.print(lit('Count:'), call('len', [id('items')])),
    S.foreach('x', id('items'), [S.print(id('x'))])
  ], { exclude: ['c', 'html', 'sql'] });

  const EXACT = ['fact', 'even', 'odd', 'sum', 'mean', 'pair', 'fib'];
  const hasKeyword = (t, k) => new RegExp('\\b' + k + (EXACT.includes(k) ? 's?\\b' : '')).test(t);

  function detect(desc, lang) {
    const t = norm(desc);
    let best = null, bestScore = 0;
    for (const tk of T) {
      if (tk.exclude && tk.exclude.includes(lang)) continue;
      let score = 0;
      for (const k of tk.keywords) if (hasKeyword(t, k)) score += k.length;
      if (score > bestScore) { best = tk; bestScore = score; }
    }
    return bestScore > 0 ? best : null;
  }

  // Free-form safety net: ALWAYS composes a runnable program from the request.
  // Known features drive the structure; quoted text is printed verbatim; a request
  // with no recognised feature still yields a starter scaffold (clearly labelled
  // in the notes) instead of a dead end. Live AI handles fully open-ended intent.
  function fallback(desc, lang, p) {
    const t = norm(desc);
    const feats = [];
    if (/loop|repeat|iterate|each|every|boucle|repet|chaque/.test(t)) feats.push('loop');
    if (/list|array|collection|items|numbers|liste|tableau|nombres|valeurs/.test(t)) feats.push('list');
    if (/input|ask|user|read|demande|saisir|saisie|utilisateur|lire/.test(t)) feats.push('input');
    if (/random|shuffle|chance|aleatoire|hasard|melanger/.test(t)) feats.push('random');
    if (/sort|order|trier|ordonner|classer/.test(t)) feats.push('sort');
    if (/print|display|show|say|affich|imprim|ecri/.test(t)) feats.push('print');
    if (/calcul|comput/.test(t)) feats.push('calculate');
    const quoted = /"([^"\n]{1,120})"|'([^'\n]{1,120})'|«\s*([^»\n]{1,120})\s*»/.exec(String(desc));
    const message = quoted ? (quoted[1] || quoted[2] || quoted[3]).trim() : null;
    const usesList = feats.includes('list') || feats.includes('sort') || feats.includes('loop') || feats.includes('random') || feats.includes('calculate');
    const scaffold = (!feats.length && !message) || feats.includes('calculate');
    const stmts = [S.comment(scaffold ? 'Best-effort starter composed from your free-form request' : 'Composed from detected features: ' + feats.join(', '))];
    if (feats.includes('input')) stmts.push(S.input('value', 'Enter a number: '));
    if (usesList) stmts.push(S.assign('data', list(p.items.map((n) => lit(n))), 'list'));
    if (feats.includes('random')) stmts.push(S.assign('pick', index(id('data'), call('rand', [call('len', [id('data')])])), 'int'));
    if (feats.includes('sort')) stmts.push(S.method('data', 'sort'));
    if (feats.includes('calculate')) {
      stmts.push(S.assign('total', lit(0), 'int'));
      stmts.push(S.foreach('x', id('data'), [S.assign('total', bin('+', id('total'), id('x')), 'int')]));
      stmts.push(S.print(lit('Total:'), id('total')));
    }
    if (feats.includes('loop')) stmts.push(S.foreach('x', id('data'), [S.print(id('x'))]));
    else if (feats.includes('list') || feats.includes('sort')) stmts.push(S.print(lit('Values:')), S.method('data', 'join'));
    if (feats.includes('random')) stmts.push(S.print(lit('Random pick:'), id('pick')));
    if (message) stmts.push(S.print(lit(message)));
    if (scaffold) {
      const request = String(desc).replace(/\s+/g, ' ').trim().slice(0, 100);
      stmts.push(S.comment('Request: ' + request));
      stmts.push(S.assign('request', lit(request), 'str'));
      stmts.push(S.print(lit('Request received:'), id('request')));
      stmts.push(S.comment('Extend this starter, or connect the live AI backend for a complete program.'));
    }
    return { stmts, label: scaffold ? 'Free-form starter' : 'Custom composition (' + (feats.join(' + ') || 'quoted text') + ')', scaffold };
  }

  function sqlBuild(desc, p) {
    const t = norm(desc);
    const tm = /(?:table|called|named)\s+([a-z_]\w*)/.exec(t);
    const table = tm ? tm[1] : ['users', 'products', 'orders', 'tasks', 'events'][p.h % 5];
    const col = /price|cost|amount/.test(t) ? 'price' : /age|year/.test(t) ? 'age' : 'score';
    const stmts = [
      { t: 'comment', text: 'Schema and sample queries for ' + table },
      { t: 'sql', text: 'CREATE TABLE ' + table + ' (' },
      { t: 'sql', text: '  id INTEGER PRIMARY KEY,' },
      { t: 'sql', text: '  name VARCHAR(120) NOT NULL,' },
      { t: 'sql', text: '  ' + col + ' INTEGER DEFAULT 0' },
      { t: 'sql', text: ');' },
      { t: 'blank' },
      { t: 'sql', text: "INSERT INTO " + table + " (name, " + col + ") VALUES ('alpha', " + p.value + "), ('beta', " + (p.value + 1) + "), ('gamma', " + (p.value + 2) + ');' },
      { t: 'blank' },
      { t: 'sql', text: 'SELECT name, ' + col + ' FROM ' + table + ' WHERE ' + col + ' >= ' + p.value + ' ORDER BY ' + col + ' DESC;' },
      { t: 'sql', text: 'SELECT COUNT(*) AS total, AVG(' + col + ') AS average FROM ' + table + ';' }
    ];
    return { stmts, label: 'SQL schema + queries (' + table + ')' };
  }
  function htmlBuild(desc, p) {
    const t = norm(desc);
    const kind = /form|input|signup/.test(t) ? 'form' : /nav|menu|header/.test(t) ? 'nav' : /gallery|grid|photos/.test(t) ? 'gallery' : 'card';
    const titleM = /(?:titled|called|heading)\s+"?([^",.\n]+)"?/.exec(t);
    const title = titleM ? titleM[1].trim() : ['Launch pad', 'Studio kit', 'Signal board', 'Nova panel'][p.h % 4];
    const hue = [262, 190, 330, 210][p.h % 4];
    const head = ['<!DOCTYPE html>', '<html lang="en">', '<head>', '  <meta charset="UTF-8">', '  <meta name="viewport" content="width=device-width, initial-scale=1.0">', '  <title>' + title + '</title>', '  <style>', '    :root { --accent: hsl(' + hue + ' 85% 55%); }', '    body { margin: 0; font-family: system-ui, sans-serif; background: #f6f5ff; color: #1c1b2e; display: grid; place-items: center; min-height: 100vh; }', '    .panel { background: #fff; border-radius: 18px; padding: 28px; box-shadow: 0 18px 44px rgba(80, 60, 200, .16); max-width: 420px; width: calc(100% - 40px); }', '    h1 { margin: 0 0 8px; font-size: 26px; }', '    p { color: #5b5872; line-height: 1.6; }', '    .btn { display: inline-block; margin-top: 14px; padding: 11px 20px; border: 0; border-radius: 10px; background: var(--accent); color: #fff; font-weight: 600; cursor: pointer; }', '    .btn:hover { filter: brightness(1.08); }', '  </style>', '</head>', '<body>'];
    let body = [];
    if (kind === 'form') body = ['  <form class="panel">', '    <h1>' + title + '</h1>', '    <p>Join the list to get early access.</p>', '    <label>Email <input type="email" placeholder="you@example.com" required style="display:block;width:100%;margin-top:6px;padding:10px;border:1px solid #ddd;border-radius:8px"></label>', '    <button class="btn" type="submit">Sign up</button>', '  </form>'];
    else if (kind === 'nav') body = ['  <nav class="panel" style="display:flex;gap:18px;align-items:center">', '    <strong>' + title + '</strong>', '    <a href="#">Home</a><a href="#">Docs</a><a href="#">About</a>', '    <button class="btn" style="margin-left:auto">Get started</button>', '  </nav>'];
    else if (kind === 'gallery') body = ['  <section class="panel">', '    <h1>' + title + '</h1>', '    <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:10px">', ...[0, 1, 2, 3, 4, 5].map((i) => '      <div style="aspect-ratio:1;border-radius:10px;background:hsl(' + ((hue + i * 24) % 360) + ' 80% 70%)"></div>'), '    </div>', '  </section>'];
    else body = ['  <article class="panel">', '    <h1>' + title + '</h1>', '    <p>A bright, responsive card generated from your description. Edit the markup and styles to make it yours.</p>', '    <button class="btn" onclick="this.textContent=\'Clicked!\'">Try me</button>', '  </article>'];
    const stmts = [...head, ...body, '</body>', '</html>'].map((line) => ({ t: 'html', text: line }));
    return { stmts, label: 'HTML/CSS ' + kind + ' (' + title + ')' };
  }

  function run(desc, lang) {
    // The local IR emitter is intentionally limited to verified profiles.
    // New languages are available through authenticated live AI only.
    if (!K.synth.P[lang] && lang !== 'sql' && lang !== 'html') return {
      supported: false,
      code: '',
      notes: ['' + K.languages.get(lang).name + ' requires the live AI backend; no local generator is advertised for this language yet.'],
      task: null
    };
    const p = extract(desc);
    let stmts = null, label = null, scaffold = false;
    if (lang === 'sql') { const b = sqlBuild(desc, p); stmts = b.stmts; label = b.label; }
    else if (lang === 'html') { const b = htmlBuild(desc, p); stmts = b.stmts; label = b.label; }
    else {
      const tk = detect(desc, lang);
      if (tk) { stmts = tk.build(lang, p); label = tk.label; }
      else { const fb = fallback(desc, lang, p); if (fb) { stmts = fb.stmts; label = fb.label; scaffold = !!fb.scaffold; } }
    }
    // Do not present a generic echo/scaffold as a successful answer to an
    // unrecognised request. In demo mode, be explicit about the supported subset;
    // full natural-language generation requires the live AI backend.
    if (scaffold) return {
      supported: false,
      code: '',
      notes: ['This request is outside the local pattern engine. Connect the live AI backend for full natural-language code generation.'],
      task: null
    };
    if (stmts && stmts.refuse) return { supported: false, code: '', notes: [stmts.refuse], task: null };
    if (!stmts) return { supported: false, code: '', notes: [], task: null };
    if (p.wantsFunction && !/func/.test(JSON.stringify(stmts.map((s) => s.t)))) {
      const fname = p.fname || 'solve';
      stmts = [S.func(fname, [], stmts, 'auto'), S.call(fname, [])];
    }
    if (p.wantsComments) stmts = [S.comment('Generated by KODRIXA from: ' + String(desc).slice(0, 80)), S.blank(), ...stmts];
    const code = emitProgram(stmts, lang);
    const notes = [
      'Pattern: ' + label,
      'Parameters: count=' + p.count + ', value=' + p.value + (p.fname ? ', name=' + p.fname : ''),
      'Modifiers: ' + [p.wantsComments && 'comments', p.wantsFunction && 'function wrapper', p.wantsRecursive && 'recursive'].filter(Boolean).join(', ') || 'none',
      'Target: ' + K.languages.get(lang).name
    ];
    if (scaffold) notes.push('Free-form starter: best-effort local composition — connect the live AI backend for a complete program from any description');
    return { supported: true, code, notes, task: label, params: p };
  }
  K.generate = { run, detect, extract, tasks: T };
})(window.KX);