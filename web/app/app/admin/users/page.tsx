import type { Metadata } from "next";
import { PageHeader, Section } from "@/components/app/Page";
import { CreateUserForm, UserRow, type AdminUser } from "@/components/auth/UserAdmin";
import { ErrorState } from "@/components/Notice";
import { api } from "@/lib/api";
import { ALL_BEARINGS, requirePermission } from "@/lib/auth";

export const metadata: Metadata = { title: "Users" };
export const dynamic = "force-dynamic";

export default async function UsersPage() {
  const me = await requirePermission("users:manage");
  const users = await api<{ items: AdminUser[] }>("/admin/users");
  const counts = users.ok ? users.data.items.reduce<Record<string, number>>((a, u) => ({ ...a, [u.role]: (a[u.role] ?? 0) + 1 }), {}) : {};
  return (
    <>
      <PageHeader title="Users">
        Create accounts, set roles, assign bearings to technicians and deactivate accounts. A role change,
        deactivation or password reset signs that person out everywhere at once.
      </PageHeader>
      <Section title="New account"><CreateUserForm assets={ALL_BEARINGS} /></Section>
      <Section title="Accounts" note={users.ok ? `${users.data.items.length} accounts: ${counts.ADMIN ?? 0} administrators, ${counts.ENGINEER ?? 0} engineers, ${counts.TECHNICIAN ?? 0} technicians` : undefined}>
        {users.ok ? (
          <ul className="grid gap-3">
            {users.data.items.map((u) => <UserRow key={u.user_id} user={u} assets={ALL_BEARINGS} isSelf={u.user_id === me.user_id} />)}
          </ul>
        ) : <ErrorState error={users.error} what="accounts" />}
      </Section>
    </>
  );
}
