import type { NextAuthOptions } from "next-auth";
import GitHubProvider from "next-auth/providers/github";

const allowedUser = (process.env.ALLOWED_GITHUB_USER || "krazy527").toLowerCase();

function githubLogin(profile: unknown): string | undefined {
  if (profile && typeof profile === "object" && "login" in profile && typeof profile.login === "string") {
    return profile.login;
  }
  return undefined;
}

export const authOptions: NextAuthOptions = {
  secret: process.env.NEXTAUTH_SECRET,
  providers: [
    GitHubProvider({
      clientId: process.env.GITHUB_OAUTH_ID || "",
      clientSecret: process.env.GITHUB_OAUTH_SECRET || "",
      authorization: { params: { scope: "read:user" } },
    }),
  ],
  callbacks: {
    async signIn({ profile }) {
      return githubLogin(profile)?.toLowerCase() === allowedUser;
    },
    async session({ session, token }) {
      if (session.user && typeof token.login === "string") {
        session.user.name = token.login;
      }
      return session;
    },
    async jwt({ token, profile }) {
      const login = githubLogin(profile);
      if (login) token.login = login;
      return token;
    },
  },
  pages: { signIn: "/login", error: "/login" },
  session: { strategy: "jwt" },
};
