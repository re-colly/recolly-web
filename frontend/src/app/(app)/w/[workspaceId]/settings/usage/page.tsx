import { Suspense } from "react";
import { Loading } from "@/components/views/redirects";
import { UsageView } from "@/components/views/settings-views";

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <UsageView />
    </Suspense>
  );
}
