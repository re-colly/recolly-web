import { Suspense } from "react";
import { Loading } from "@/components/views/redirects";
import { WorkspaceRedirect } from "@/components/views/redirects";

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <WorkspaceRedirect />
    </Suspense>
  );
}
