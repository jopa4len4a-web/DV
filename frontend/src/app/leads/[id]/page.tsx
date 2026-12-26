import { redirect } from 'next/navigation';

export default function LeadRedirect({ params }: { params: { id: string } }) {
  redirect(`/leads?id=${params.id}`);
}
