import { Suspense } from "react";
import { Loading } from "@/components/views/redirects";
import { DecisionsView } from "@/components/views/decisions-view";

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <DecisionsView />
    </Suspense>
  );
}
