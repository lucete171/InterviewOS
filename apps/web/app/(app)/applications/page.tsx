import { ApplicationsView } from "./applications-view";

export default function ApplicationsPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Applications</h1>
        <p className="text-sm text-muted-foreground">
          One workspace per company you&apos;re targeting.
        </p>
      </div>
      <ApplicationsView />
    </div>
  );
}
