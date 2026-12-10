import { Suspense } from "react";
import { Loading } from "@/components/views/redirects";
import { WorkspaceKeysView } from "@/components/views/settings-views";

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <WorkspaceKeysView />
    </Suspense>
  );
}
