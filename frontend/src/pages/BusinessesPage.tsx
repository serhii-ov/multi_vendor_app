import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { ErrorMessage, LoadStatus, useAction, useLoad } from "../ui";
import { ROLE_NAMES, vendorsApi, type MyInvitation } from "../vendorsApi";
import { VendorForm } from "./VendorForm";

export function BusinessesPage() {
  const memberships = useLoad(vendorsApi.list);
  return (
    <>
      <InvitationsSection onAccepted={memberships.reload} />
      <section className="card">
        <h1>My businesses</h1>
        {!memberships.data || memberships.error ? <LoadStatus {...memberships} /> : (
          <>
            {memberships.data.length === 0 && <p>You do not own or work for a business yet.</p>}
            <ul className="list">
              {memberships.data.map(({ member_id, role, job_title, is_suspended, vendor }) => (
                <li key={member_id}>
                  <div className="item">
                    <div className="grow">
                      {is_suspended
                        ? <strong>{vendor.name}</strong>
                        : <Link to={`/businesses/${vendor.id}`}>{vendor.name}</Link>}
                      {vendor.is_verified && <> <span className="badge ok">Verified</span></>}
                      {job_title && <p className="muted">{job_title}</p>}
                    </div>
                    <span className={role === "owner" ? "badge ok" : "badge"}>
                      {is_suspended ? "Suspended" : ROLE_NAMES[role]}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
      <CreateSection />
    </>
  );
}

/** Invitations the current user has received. Hidden when there are none. */
function InvitationsSection({ onAccepted }: { onAccepted: () => void }) {
  const { data, error, setData, reload } = useLoad(vendorsApi.myInvitations);
  if (!error && !data?.length) return null;
  return (
    <section className="card">
      <h2>Invitations</h2>
      {!data || error ? <LoadStatus error={error} reload={reload} /> : (
        <ul className="list">
          {data.map((invitation) => (
            <InvitationItem key={invitation.id} invitation={invitation}
              onAnswered={(accepted) => {
                setData((all) => all && all.filter(({ id }) => id !== invitation.id));
                if (accepted) onAccepted();
              }} />
          ))}
        </ul>
      )}
    </section>
  );
}

function InvitationItem({ invitation, onAnswered }: {
  invitation: MyInvitation;
  onAnswered: (accepted: boolean) => void;
}) {
  const { pending, error, run } = useAction();

  const answer = (accept: boolean) => void run(async () => {
    if (accept) await vendorsApi.acceptInvitation(invitation.id);
    else await vendorsApi.declineInvitation(invitation.id);
    onAnswered(accept);
  });

  return (
    <li>
      <div className="item">
        <div className="grow">
          <strong>{invitation.vendor_name}</strong>
          {invitation.job_title && <p className="muted">{invitation.job_title}</p>}
        </div>
        <button disabled={pending} onClick={() => answer(true)}>Accept</button>
        <button className="secondary" disabled={pending} onClick={() => answer(false)}>Decline</button>
      </div>
      <ErrorMessage error={error} />
    </li>
  );
}

function CreateSection() {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  return (
    <section className="card">
      <h2>New business</h2>
      {open ? (
        <VendorForm
          onCancel={() => setOpen(false)}
          onSave={async (input) => {
            const { vendor } = await vendorsApi.create(input);
            await navigate(`/businesses/${vendor.id}`);
          }}
        />
      ) : (
        <>
          <p>Create a business to invite staff and manage working hours. You become its owner.</p>
          <div className="actions"><button onClick={() => setOpen(true)}>Create a business…</button></div>
        </>
      )}
    </section>
  );
}
