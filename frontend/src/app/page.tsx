import { Suspense } from "react";
import { Loading } from "@/components/views/redirects";
import { HomeRedirect } from "@/components/views/redirects";

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <HomeRedirect />
    </Suspense>
  );
}
