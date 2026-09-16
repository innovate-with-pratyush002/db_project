import test from 'node:test';
import assert from 'node:assert/strict';

test('Next.js Middleware Route Protection Test Suite', async (t) => {
  const { middleware } = await import('../middleware.ts');

  function createMockRequest(urlPath, cookies = {}) {
    const url = new URL(`http://localhost:3000${urlPath}`);
    return {
      url: url.toString(),
      nextUrl: url,
      cookies: {
        get: (name) => (cookies[name] ? { name, value: cookies[name] } : undefined),
      },
    };
  }

  await t.test('1. Redirects unauthenticated /dashboard request to /login?next=/dashboard', () => {
    const req = createMockRequest('/dashboard');
    const res = middleware(req);

    assert.equal(res.status, 307);
    const location = res.headers.get('location');
    assert.match(location, /\/login\?next=%2Fdashboard$/);
  });

  await t.test('2. Redirects unauthenticated nested /dashboard/queries request to /login?next=...', () => {
    const req = createMockRequest('/dashboard/queries');
    const res = middleware(req);

    assert.equal(res.status, 307);
    const location = res.headers.get('location');
    assert.match(location, /\/login\?next=%2Fdashboard%2Fqueries$/);
  });

  await t.test('3. Allows authenticated user with session cookie to access /dashboard', () => {
    const req = createMockRequest('/dashboard', { dba_session: '1' });
    const res = middleware(req);

    // NextResponse.next() continues without redirect
    assert.equal(res.status, 200);
    assert.equal(res.headers.get('location'), null);
  });

  await t.test('4. Allows authenticated user with refresh_token cookie to access /dashboard', () => {
    const req = createMockRequest('/dashboard/analysis', { refresh_token: 'valid-refresh-token' });
    const res = middleware(req);

    assert.equal(res.status, 200);
    assert.equal(res.headers.get('location'), null);
  });

  await t.test('5. Redirects authenticated user visiting /login directly to /dashboard', () => {
    const req = createMockRequest('/login', { dba_session: '1' });
    const res = middleware(req);

    assert.equal(res.status, 307);
    const location = res.headers.get('location');
    assert.match(location, /\/dashboard$/);
  });

  await t.test('6. Allows unauthenticated visitor to access public /report/:runId with token', () => {
    const req = createMockRequest('/report/run-9842?token=signed_test_token_abc');
    const res = middleware(req);

    assert.equal(res.status, 200);
    assert.equal(res.headers.get('location'), null);
  });

  await t.test('7. Allows unauthenticated visitor to access /report/:runId without token (shows friendly error)', () => {
    const req = createMockRequest('/report/run-9842');
    const res = middleware(req);

    assert.equal(res.status, 200);
    assert.equal(res.headers.get('location'), null);
  });
});
