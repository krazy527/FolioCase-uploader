export function sameOrigin(request: Request) {
  const expected = new URL(process.env.NEXTAUTH_URL || request.url).origin;
  return request.headers.get("origin") === expected;
}
