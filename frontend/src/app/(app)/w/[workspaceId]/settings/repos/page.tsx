import { Suspense } from "react";
import { Loading } from "@/components/views/redirects";
import { ReposView } from "@/components/views/settings-views";

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <ReposView />
    </Suspense>
  );
}
