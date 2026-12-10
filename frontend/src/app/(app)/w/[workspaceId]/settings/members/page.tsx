import { Suspense } from "react";
import { Loading } from "@/components/views/redirects";
import { MembersView } from "@/components/views/settings-views";

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <MembersView />
    </Suspense>
  );
}
