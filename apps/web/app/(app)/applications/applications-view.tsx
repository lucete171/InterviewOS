"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

type Application = {
  id: string;
  company_name: string;
  role_title: string;
  homepage_url: string | null;
  status: string;
  created_at: string;
};

export function ApplicationsView() {
  const [apps, setApps] = useState<Application[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [companyName, setCompanyName] = useState("");
  const [roleTitle, setRoleTitle] = useState("");
  const [homepageUrl, setHomepageUrl] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function load() {
    try {
      setLoading(true);
      const data = await apiFetch<Application[]>("/api/v1/applications");
      setApps(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await apiFetch<Application>("/api/v1/applications", {
        method: "POST",
        body: JSON.stringify({
          company_name: companyName,
          role_title: roleTitle,
          homepage_url: homepageUrl || null
        })
      });
      setCompanyName("");
      setRoleTitle("");
      setHomepageUrl("");
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to create");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-8">
      <form
        onSubmit={create}
        className="grid gap-3 rounded-lg border border-border p-4 md:grid-cols-4"
      >
        <Input
          placeholder="Company"
          value={companyName}
          onChange={(e) => setCompanyName(e.target.value)}
          required
        />
        <Input
          placeholder="Role"
          value={roleTitle}
          onChange={(e) => setRoleTitle(e.target.value)}
          required
        />
        <Input
          placeholder="Homepage URL (optional)"
          value={homepageUrl}
          onChange={(e) => setHomepageUrl(e.target.value)}
        />
        <Button type="submit" disabled={submitting}>
          {submitting ? "Creating..." : "Add application"}
        </Button>
        {error && (
          <p className="md:col-span-4 text-sm text-red-600">{error}</p>
        )}
      </form>

      {loading ? (
        <p className="text-sm text-muted-foreground">Loading…</p>
      ) : apps.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          No applications yet. Add your first target above.
        </p>
      ) : (
        <ul className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {apps.map((app) => (
            <li
              key={app.id}
              className="rounded-lg border border-border p-4 hover:bg-muted"
            >
              <div className="text-sm font-semibold">{app.company_name}</div>
              <div className="text-sm text-muted-foreground">{app.role_title}</div>
              {app.homepage_url && (
                <div className="mt-2 truncate text-xs text-muted-foreground">
                  {app.homepage_url}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
