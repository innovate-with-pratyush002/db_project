import { NextResponse } from 'next/server.js';
import type { NextRequest } from 'next/server.js';

/**
 * Next.js Edge Middleware for Route Protection
 * 
 * Protects all /dashboard/* routes.
 * Public routes like /report/* are strictly excluded from authentication.
 * Redirects unauthenticated requests to /login with preserving the return URL (?next=).
 * Redirects authenticated users away from /login back to /dashboard.
 */
export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;

  // Check for presence of session indicator cookie or backend refresh cookie
  const sessionCookie = request.cookies.get('dba_session')?.value;
  const refreshCookie = request.cookies.get('refresh_token')?.value;
  const isAuthenticated = Boolean(sessionCookie || refreshCookie);

  const isProtectedRoute = pathname.startsWith('/dashboard');
  const isAuthRoute = pathname === '/login' || pathname === '/register';

  // 1. Unauthenticated user trying to access protected dashboard routes
  if (isProtectedRoute && !isAuthenticated) {
    const loginUrl = new URL('/login', request.url);
    loginUrl.searchParams.set('next', pathname);
    return NextResponse.redirect(loginUrl);
  }

  // 2. Authenticated user trying to access login or register page
  if (isAuthRoute && isAuthenticated) {
    const dashboardUrl = new URL('/dashboard', request.url);
    return NextResponse.redirect(dashboardUrl);
  }

  return NextResponse.next();
}

export const config = {
  matcher: [
    '/dashboard/:path*',
    '/login',
  ],
};
