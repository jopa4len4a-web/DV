'use client';

import { useRouter, useParams } from 'next/navigation';
import { useEffect } from 'react';

export default function LeadRedirect() {
  const router = useRouter();
  const params = useParams();
  useEffect(() => {
    router.replace(`/leads?id=${params.id}`);
  }, [router, params.id]);
  return null;
}
