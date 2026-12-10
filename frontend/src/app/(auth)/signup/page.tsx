import { Suspense } from "react";
import { Loading } from "@/components/views/redirects";
import { SignupView } from "@/components/views/auth-views";

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <SignupView />
    </Suspense>
  );
}
