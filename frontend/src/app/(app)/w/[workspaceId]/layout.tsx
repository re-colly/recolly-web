import { Suspense } from "react";
import { AppShell } from "@/components/shell/app-shell";
import { Loading } from "@/components/views/redirects";

export default function WorkspaceLayout({ children }: LayoutProps<"/w/[workspaceId]">) {
  return (
    <Suspense fallback={<Loading />}>
      <AppShell>{children}</AppShell>
    </Suspense>
  );
}
