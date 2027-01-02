import { useState, type SubmitEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { downloadJson } from "../download";
import { ErrorMessage, Field, LoadStatus, text, useAction, useLoad } from "../ui";
import { ROLE_NAMES, vendorsApi, type Invitation, type Member, type Membership, type Vendor } from "../vendorsApi";
import { CompanySection } from "./CompanySection";
import { ServicesSection } from "./ServicesSection";
import { VendorForm } from "./VendorForm";

export function BusinessPage() {
  const { vendorId = "" } = useParams();
  return <Business key={vendorId} vendorId={vendorId} />;
}

function Business({ vendorId }: { vendorId: string }) {
  const { data: me, error, setData, reload } = useLoad(() => vendorsApi.detail(vendorId));
  const [removals, setRemovals] = useState(0);
  if (!me) return <section className="card"><LoadStatus error={error} reload={reload} /></section>;
  const isManager = me.role !== "staff"; // only hides buttons: the backend checks every request
  return (
    <>
      <p><Link to="/businesses">← My businesses</Link></p>
      <section className="card">
        <h1>{me.vendor.name} {me.vendor.is_verified && <span className="badge ok">Verified</span>}</h1>
        {isManager ? (
          <VendorForm vendor={me.vendor}
            onSave={async (input) => setData(await vendorsApi.update(vendorId, input))} />
        ) : <Details vendor={me.vendor} />}
        <div className="actions">
          <Link className="button" to={`/businesses/${vendorId}/bookings`}>
            {isManager ? "Bookings" : "Bookings with me"}
          </Link>
          {isManager && <Link className="button secondary" to={`/businesses/${vendorId}/reviews`}>Reviews</Link>}
        </div>
        <p>
          <Link to={`/b/${vendorId}`}>Public page</Link>{" "}
          <span className="muted">
            Anyone with the link sees the details above, the services that are not hidden, and the
            names, photos and job titles of those who provide them.
          </span>
        </p>
      </section>
      <TeamSection me={me} onTransferred={setData} onMemberRemoved={() => setRemovals((n) => n + 1)} />
      {/* Who leaves the team no longer provides services: `key` loads them again. */}
      <ServicesSection key={`services-${removals}`} me={me} />
      {isManager && <InvitationsSection vendorId={vendorId} />}
      {isManager && (
        // A new name can send the company back to review: `key` loads its status again.
        <CompanySection key={me.vendor.name} vendorId={vendorId} isOwner={me.role === "owner"} onSubmitted={reload} />
      )}
      {isManager && <RecordsSection me={me} />}
    </>
  );
}

function RecordsSection({ me }: { me: Membership }) {
  const { pending, error, run } = useAction();
  return (
    <section className="card">
      <h2>History and data</h2>
      <ErrorMessage error={error} />
      <div className="actions">
        <Link className="button secondary" to={`/businesses/${me.vendor.id}/history`}>Show history</Link>
        {me.role === "owner" && (
          <button className="secondary" disabled={pending}
            onClick={() => void run(async () =>
              downloadJson(await vendorsApi.exportData(me.vendor.id), "business-data"))}>
            {pending ? "Preparing…" : "Download all data"}
          </button>
        )}
      </div>
    </section>
  );
}

function Details({ vendor }: { vendor: Vendor }) {
  return (
    <>
      {vendor.description && <p className="pre-line">{vendor.description}</p>}
      {vendor.email && <p>Email: <a href={`mailto:${vendor.email}`}>{vendor.email}</a></p>}
      {vendor.phone_number && <p>Phone: <a href={`tel:${vendor.phone_number}`}>{vendor.phone_number}</a></p>}
      {vendor.address && <p className="pre-line">Address: {vendor.address}</p>}
      <p className="muted">Time zone: {vendor.timezone} · Currency: {vendor.currency}</p>
    </>
  );
}

function TeamSection({ me, onTransferred, onMemberRemoved }: {
  me: Membership;
  onTransferred: (me: Membership) => void;
  onMemberRemoved: () => void;
}) {
  const vendorId = me.vendor.id;
  const navigate = useNavigate();
  const { data, error, setData, reload } = useLoad(() => vendorsApi.members(vendorId));
  return (
    <section className="card">
      <h2>Team</h2>
      {!data ? <LoadStatus error={error} reload={reload} /> : (
        <ul className="list">
          {data.map((member) => (
            <MemberItem key={member.id} me={me} member={member}
              onChanged={(changed) =>
                setData((all) => all && all.map((m) => (m.id === changed.id ? changed : m)))}
              onTransferred={(changedMe) => {
                onTransferred(changedMe);
                reload();
              }}
              onRemoved={() => {
                if (member.id === me.member_id) void navigate("/businesses");
                else {
                  setData((all) => all && all.filter((m) => m.id !== member.id));
                  onMemberRemoved();
                }
              }} />
          ))}
        </ul>
      )}
    </section>
  );
}

function MemberItem({ me, member, onChanged, onTransferred, onRemoved }: {
  me: Membership;
  member: Member;
  onChanged: (member: Member) => void;
  onTransferred: (me: Membership) => void;
  onRemoved: () => void;
}) {
  const vendorId = me.vendor.id;
  const isOwner = me.role === "owner";
  const isMe = member.id === me.member_id;
  const isManager = me.role !== "staff";
  // The same rule as VendorMember.can_manage() in the backend.
  const canManage = !isMe && (isOwner || (isManager && member.role === "staff"));
  const { pending, error, run } = useAction();
  const [editing, setEditing] = useState(false);
  const [transferring, setTransferring] = useState(false);

  function saveTitle(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const job_title = text(new FormData(event.currentTarget), "job_title");
    void run(async () => {
      onChanged(await vendorsApi.updateMember(vendorId, member.id, { job_title }));
      setEditing(false);
    });
  }

  const change = (request: () => Promise<Member>) => void run(async () => onChanged(await request()));

  function suspend() {
    const question = `Suspend ${member.full_name}? They lose access to ${me.vendor.name} until you restore it. Nothing is deleted.`;
    if (window.confirm(question)) change(() => vendorsApi.suspendMember(vendorId, member.id));
  }

  function transfer(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const password = text(new FormData(event.currentTarget), "password");
    void run(async () => {
      const changedMe = await vendorsApi.transferOwnership(vendorId, member.id, password);
      setTransferring(false);
      onTransferred(changedMe);
    });
  }

  function remove() {
    const question = isMe
      ? `Leave ${me.vendor.name}? Your working hours and time off there will be deleted.`
      : `Remove ${member.full_name} from the team? Their working hours and time off will be deleted.`;
    if (!window.confirm(question)) return;
    void run(async () => {
      await vendorsApi.removeMember(vendorId, member.id);
      onRemoved();
    });
  }

  return (
    <li>
      <div className="item">
        {member.avatar
          ? <img className="avatar small" src={member.avatar} alt="" />
          : <div className="avatar small" aria-hidden="true">{member.full_name.slice(0, 1)}</div>}
        <div className="grow">
          <strong>{member.full_name}</strong>{isMe && " (you)"}
          <p className="muted">
            {[ROLE_NAMES[member.role], member.job_title].filter(Boolean).join(" · ")}
          </p>
        </div>
        {member.is_suspended && <span className="badge">Suspended</span>}
      </div>
      <div className="actions">
        {(isManager || isMe) && (
          <Link className="button secondary" to={`/businesses/${vendorId}/members/${member.id}`}>Work time</Link>
        )}
        {(canManage || (isMe && isManager)) && !editing && (
          <button className="secondary" onClick={() => setEditing(true)}>Edit job title</button>
        )}
        {isOwner && !isMe && !member.is_suspended && (
          <>
            <button className="secondary" disabled={pending}
              onClick={() => change(() =>
                vendorsApi.setRole(vendorId, member.id, member.role === "admin" ? "staff" : "admin"))}>
              {member.role === "admin" ? "Remove admin role" : "Make admin"}
            </button>
            {!transferring && (
              <button className="secondary" disabled={pending} onClick={() => setTransferring(true)}>
                Transfer ownership…
              </button>
            )}
          </>
        )}
        {canManage && (member.is_suspended
          ? (
            <button className="secondary" disabled={pending}
              onClick={() => change(() => vendorsApi.restoreMember(vendorId, member.id))}>
              Restore access
            </button>
          )
          : <button className="secondary" disabled={pending} onClick={suspend}>Suspend</button>
        )}
        {(canManage || (isMe && !isOwner)) && (
          <button className="secondary" disabled={pending} onClick={remove}>{isMe ? "Leave" : "Remove"}</button>
        )}
      </div>
      {editing && (
        <form onSubmit={saveTitle}>
          <Field label="Job title" name="job_title" maxLength={100} required={false} autoFocus
            defaultValue={member.job_title} error={error?.fields.job_title} />
          <div className="actions">
            <button disabled={pending}>{pending ? "Saving…" : "Save"}</button>
            <button type="button" className="secondary" disabled={pending} onClick={() => setEditing(false)}>Cancel</button>
          </div>
        </form>
      )}
      {transferring && (
        <form onSubmit={transfer}>
          <p>
            {member.full_name} becomes the owner of {me.vendor.name}, and you become an admin.
            Only the new owner can undo this.
          </p>
          <Field label="Enter your password to confirm" name="password" type="password"
            autoComplete="current-password" autoFocus error={error?.fields.password} />
          <div className="actions">
            <button className="danger" disabled={pending}>{pending ? "Transferring…" : "Transfer ownership"}</button>
            <button type="button" className="secondary" disabled={pending}
              onClick={() => setTransferring(false)}>Cancel</button>
          </div>
        </form>
      )}
      {!error?.fields.job_title && !error?.fields.password && <ErrorMessage error={error} />}
    </li>
  );
}

/** Invitations that were sent and nobody has answered yet. */
function InvitationsSection({ vendorId }: { vendorId: string }) {
  const { data, error: loadError, setData, reload } = useLoad(() => vendorsApi.invitations(vendorId));
  const { pending, error, run } = useAction();

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    void run(async () => {
      const invitation = await vendorsApi.invite(vendorId, {
        email: text(form, "email"), job_title: text(form, "job_title"),
      });
      setData((all) => [invitation, ...(all ?? [])]);
      element.reset();
    });
  }

  return (
    <section className="card">
      <h2>Invite staff</h2>
      <p>We email the invitation. The person joins after accepting it on their Businesses page, within 30 days.</p>
      {!data ? <LoadStatus error={loadError} reload={reload} /> : (
        <>
          <form onSubmit={submit}>
            <ErrorMessage error={error} />
            <div className="row">
              <Field label="Email" name="email" type="email" maxLength={254} error={error?.fields.email} />
              <Field label="Job title (optional)" name="job_title" maxLength={100} required={false}
                error={error?.fields.job_title} />
            </div>
            <div className="actions"><button disabled={pending}>{pending ? "Sending…" : "Send invitation"}</button></div>
          </form>
          {data.length > 0 && (
            <ul className="list" aria-label="Pending invitations">
              {data.map((invitation) => (
                <SentInvitation key={invitation.id} vendorId={vendorId} invitation={invitation}
                  onCancelled={() => setData((all) => all && all.filter(({ id }) => id !== invitation.id))} />
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}

function SentInvitation({ vendorId, invitation, onCancelled }: {
  vendorId: string;
  invitation: Invitation;
  onCancelled: () => void;
}) {
  const { pending, error, run } = useAction();
  return (
    <li>
      <div className="item">
        <div className="grow">
          <strong>{invitation.email}</strong>
          <p className="muted">
            {invitation.job_title && `${invitation.job_title} · `}
            Invited {new Date(invitation.created_at).toLocaleDateString("en-GB")}
          </p>
        </div>
        <button className="secondary" disabled={pending}
          onClick={() => void run(async () => {
            await vendorsApi.cancelInvitation(vendorId, invitation.id);
            onCancelled();
          })}>
          Cancel invitation
        </button>
      </div>
      <ErrorMessage error={error} />
    </li>
  );
}
