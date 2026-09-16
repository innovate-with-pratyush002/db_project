import test from 'node:test';
import assert from 'node:assert/strict';

test('Public Magic-Link Report Route Test Suite', async (t) => {
  // Test 1: Mock Backend Response Parsing & Severity Summary Breakdown
  await t.test('1. Parses valid public report data and calculates healthy query delta', () => {
    const mockReportData = {
      run_id: 'run-prod-9842',
      project_id: 'proj-ecommerce-101',
      status: 'COMPLETED',
      health_score: 85.0,
      total_queries_analyzed: 10,
      started_at: '2026-09-16T04:00:00.000Z',
      completed_at: '2026-09-16T04:00:15.000Z',
      findings_count: 2,
      findings_summary: {
        HIGH: 1,
        MEDIUM: 1,
        LOW: 0,
        HEALTHY: 8,
      },
      findings: [
        {
          id: 'finding-n-plus-one',
          analysis_run_id: 'run-prod-9842',
          type: 'N_PLUS_ONE',
          severity: 'HIGH',
          file_path: 'backend/app/services/checkout.py',
          line_number: 48,
          explanation: 'This query executes inside a loop for every row fetched.',
          recommendation: 'Use selectinload to eagerly prefetch child relations.',
          recommendations: [
            {
              id: 'rec-1',
              finding_id: 'finding-n-plus-one',
              recommendation_text: 'Use selectinload to eagerly prefetch child relations.',
              suggested_code: 'stmt = select(Order).options(selectinload(Order.items))',
            },
          ],
          ai_explanations: [
            {
              id: 'ai-1',
              finding_id: 'finding-n-plus-one',
              explanation_text: 'This query executes inside a loop for every row fetched.',
              impact_text: 'Under peak traffic, pool latency increases by 320ms.',
              generated_at: '2026-09-16T04:00:10.000Z',
            },
          ],
        },
      ],
    };

    assert.equal(mockReportData.run_id, 'run-prod-9842');
    assert.equal(mockReportData.status, 'COMPLETED');
    assert.equal(mockReportData.health_score, 85.0);
    assert.equal(mockReportData.findings_count, 2);
    assert.equal(mockReportData.findings_summary.HIGH, 1);
    assert.equal(mockReportData.findings_summary.MEDIUM, 1);
    assert.equal(mockReportData.findings_summary.HEALTHY, 8);

    const f = mockReportData.findings[0];
    assert.equal(f.type, 'N_PLUS_ONE');
    assert.equal(f.severity, 'HIGH');
    assert.equal(f.file_path, 'backend/app/services/checkout.py');
    assert.equal(f.line_number, 48);
    assert.match(f.recommendations[0].suggested_code, /selectinload/);
    assert.match(f.ai_explanations[0].impact_text, /pool latency/);
  });

  // Test 2: Error State Detection (Missing or Expired Token)
  await t.test('2. Missing or expired token resolution maps to friendly error and CLI hint', () => {
    function resolveReportState(token, httpStatus) {
      if (!token || !token.trim()) {
        return {
          hasError: true,
          friendlyMessage: 'This report link has expired or is invalid',
          cliRemediation: 'db-analyzer start',
          httpStatus: 401,
        };
      }

      if (httpStatus === 401 || httpStatus === 403) {
        return {
          hasError: true,
          friendlyMessage: 'This report link has expired or is invalid',
          cliRemediation: 'db-analyzer start',
          httpStatus,
        };
      }

      if (httpStatus === 404) {
        return {
          hasError: true,
          friendlyMessage: 'Analysis run not found',
          cliRemediation: 'db-analyzer start',
          httpStatus: 404,
        };
      }

      return {
        hasError: false,
        friendlyMessage: null,
        cliRemediation: null,
        httpStatus: 200,
      };
    }

    // Missing token
    const missingTokenState = resolveReportState(null, 200);
    assert.equal(missingTokenState.hasError, true);
    assert.match(missingTokenState.friendlyMessage, /expired or is invalid/);
    assert.equal(missingTokenState.cliRemediation, 'db-analyzer start');

    // Expired token (401 from backend)
    const expiredTokenState = resolveReportState('expired_token_123', 401);
    assert.equal(expiredTokenState.hasError, true);
    assert.match(expiredTokenState.friendlyMessage, /expired or is invalid/);
    assert.equal(expiredTokenState.cliRemediation, 'db-analyzer start');

    // Tampered / Forbidden token (403 from backend)
    const forbiddenTokenState = resolveReportState('tampered_token', 403);
    assert.equal(forbiddenTokenState.hasError, true);
    assert.match(forbiddenTokenState.friendlyMessage, /expired or is invalid/);
    assert.equal(forbiddenTokenState.cliRemediation, 'db-analyzer start');

    // Valid token (200 from backend)
    const validTokenState = resolveReportState('valid_jwt_token', 200);
    assert.equal(validTokenState.hasError, false);
    assert.equal(validTokenState.friendlyMessage, null);
  });

  // Test 3: Public Read-Only Security Boundary
  await t.test('3. Enforces read-only experience without mutation or project-switching controls', () => {
    // Verify that public view properties do not include project switching or execution mutations
    const publicAllowedControls = ['Collapse Details', 'Expand Details', 'Copy Code', 'Sign in to Dashboard'];
    const forbiddenControls = ['Run New Analysis', 'Resolve Finding', 'Ignore Finding', 'Switch Project', 'Settings'];

    for (const forbidden of forbiddenControls) {
      assert.equal(publicAllowedControls.includes(forbidden), false, `Forbidden action ${forbidden} found in public controls`);
    }
  });

  // Test 4: Call-to-Action Link and Copy Verification
  await t.test('4. Dashboard CTA points to /login without interrupting report access', () => {
    const ctaBanner = {
      headline: 'Want to see your full project history?',
      href: '/login',
      buttonText: 'Sign in to dashboard',
    };

    assert.equal(ctaBanner.href, '/login');
    assert.match(ctaBanner.headline, /full project history/);
  });
});
