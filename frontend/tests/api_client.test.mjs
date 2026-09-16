import test from 'node:test';
import assert from 'node:assert/strict';

// Test simulated environment
let mockStorageAccessed = false;
globalThis.localStorage = {
  getItem: () => { mockStorageAccessed = true; return null; },
  setItem: () => { mockStorageAccessed = true; },
};
globalThis.sessionStorage = {
  getItem: () => { mockStorageAccessed = true; return null; },
  setItem: () => { mockStorageAccessed = true; },
};

// Mock document for cookie tests
globalThis.document = {
  cookie: '',
};

test('API Client Layer Functional Test Suite', async (t) => {
  // Dynamic import of built/source module
  const {
    apiClient,
    setAccessToken,
    getAccessToken,
    setOnUnauthenticated,
    ApiClientError,
    api,
  } = await import('../lib/api-client.ts');

  await t.test('1. In-Memory Token Storage - Zero LocalStorage/SessionStorage Access', () => {
    mockStorageAccessed = false;
    setAccessToken('test-access-token-123');

    assert.equal(getAccessToken(), 'test-access-token-123');
    assert.equal(mockStorageAccessed, false, 'localStorage or sessionStorage was accessed!');
    assert.match(globalThis.document.cookie, /dba_session=1/, 'Session cookie was not synchronized');

    setAccessToken(null);
    assert.equal(getAccessToken(), null);
    assert.equal(mockStorageAccessed, false);
  });

  await t.test('2. Automatic Bearer Header & Credentials Injection', async () => {
    setAccessToken('bearer-jwt-token-abc');

    let interceptedUrl = '';
    let interceptedHeaders = {};
    let interceptedCredentials = '';

    globalThis.fetch = async (url, options) => {
      interceptedUrl = url;
      interceptedHeaders = Object.fromEntries(options.headers.entries());
      interceptedCredentials = options.credentials;

      return new Response(JSON.stringify({ success: true }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    };

    const result = await api.get('/projects');
    assert.equal(result.success, true);
    assert.match(interceptedUrl, /\/projects$/);
    assert.equal(interceptedHeaders.authorization, 'Bearer bearer-jwt-token-abc');
    assert.equal(interceptedCredentials, 'include', 'credentials: include must be set for httpOnly cookies');

    setAccessToken(null);
  });

  await t.test('3. 401 Interception, Silent Refresh, and Transparent Retry', async () => {
    setAccessToken('stale-expired-token');

    let requestCount = 0;
    let refreshCalled = false;

    globalThis.fetch = async (url, options) => {
      requestCount++;
      const headers = options?.headers instanceof Headers
        ? Object.fromEntries(options.headers.entries())
        : (options?.headers || {});

      if (url.includes('/auth/refresh')) {
        refreshCalled = true;
        assert.equal(options.credentials, 'include', 'Refresh must include credentials');
        return new Response(
          JSON.stringify({
            access_token: 'new-fresh-token-xyz',
            token_type: 'bearer',
            expires_in: 900,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        );
      }

      if (url.includes('/sensitive-resource')) {
        if (headers.authorization === 'Bearer stale-expired-token') {
          return new Response(JSON.stringify({ detail: 'Token expired' }), {
            status: 401,
            headers: { 'Content-Type': 'application/json' },
          });
        }
        if (headers.authorization === 'Bearer new-fresh-token-xyz') {
          return new Response(JSON.stringify({ message: 'Access granted with new token' }), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          });
        }
      }

      return new Response('Not found', { status: 404 });
    };

    const res = await apiClient('/sensitive-resource');
    assert.equal(res.message, 'Access granted with new token');
    assert.equal(refreshCalled, true, 'Refresh endpoint was not invoked');
    assert.equal(getAccessToken(), 'new-fresh-token-xyz', 'In-memory token was not updated');

    setAccessToken(null);
  });

  await t.test('4. Centralized FastAPI Error Parsing', async () => {
    // String detail
    globalThis.fetch = async () =>
      new Response(JSON.stringify({ detail: 'Project with this name already exists' }), {
        status: 409,
        headers: { 'Content-Type': 'application/json' },
      });

    await assert.rejects(
      async () => await apiClient('/projects'),
      (err) => {
        assert(err instanceof ApiClientError);
        assert.equal(err.status, 409);
        assert.equal(err.message, 'Project with this name already exists');
        return true;
      }
    );

    // Pydantic validation array
    globalThis.fetch = async () =>
      new Response(
        JSON.stringify({
          detail: [
            { loc: ['body', 'password'], msg: 'String should have at least 8 characters', type: 'string_too_short' },
          ],
        }),
        { status: 422, headers: { 'Content-Type': 'application/json' } }
      );

    await assert.rejects(
      async () => await apiClient('/auth/login', { method: 'POST' }),
      (err) => {
        assert(err instanceof ApiClientError);
        assert.equal(err.status, 422);
        assert.match(err.message, /password: String should have at least 8 characters/);
        return true;
      }
    );
  });

  await t.test('5. Unauthenticated Callback Triggered When Refresh Fails', async () => {
    setAccessToken('bad-token');
    let unauthFired = false;
    setOnUnauthenticated(() => {
      unauthFired = true;
    });

    globalThis.fetch = async (url) => {
      if (url.includes('/auth/refresh')) {
        return new Response(JSON.stringify({ detail: 'Refresh token expired' }), {
          status: 401,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response(JSON.stringify({ detail: 'Unauthorized' }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' },
      });
    };

    await assert.rejects(
      async () => await apiClient('/projects'),
      (err) => {
        assert.equal(err.status, 401);
        return true;
      }
    );

    assert.equal(unauthFired, true, 'Unauthenticated callback was not triggered');
    assert.equal(getAccessToken(), null, 'Access token was not cleared');
  });
});
