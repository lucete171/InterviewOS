import Link from "next/link";
import { redirect } from "next/navigation";
import { createClient } from "@/lib/supabase/server";
import { SignOutButton } from "./sign-out-button";

export default async function AppLayout({
  children
}: {
  children: React.ReactNode;
}) {
  const supabase = createClient();
  const {
    data: { user }
  } = await supabase.auth.getUser();

  if (!user) {
    redirect("/login");
  }

  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b border-border">
        <div className="container flex h-14 items-center justify-between">
          <Link href="/applications" className="text-sm font-semibold tracking-tight">
            InterviewOS
          </Link>
          <nav className="flex items-center gap-4 text-sm text-muted-foreground">
            <Link href="/applications" className="hover:text-foreground">
              Applications
            </Link>
            <Link href="/library" className="hover:text-foreground">
              Library
            </Link>
            <Link href="/settings" className="hover:text-foreground">
              Settings
            </Link>
            <span className="text-xs">{user.email}</span>
            <SignOutButton />
          </nav>
        </div>
      </header>
      <main className="container flex-1 py-8">{children}</main>
    </div>
  );
}
