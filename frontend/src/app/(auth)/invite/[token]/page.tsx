import { Suspense } from "react";
import { Loading } from "@/components/views/redirects";
import { InviteView } from "@/components/views/auth-views";

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <InviteView />
    </Suspense>
  );
}
