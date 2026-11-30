import { useEffect, useRef, useState } from 'react'
import type { User } from './api'
import { useMotion } from './Motion'

const roleLabel = (role: string) => role.replaceAll('_', ' ').toLowerCase().replace(/\b\w/g, (letter) => letter.toUpperCase()).replace(/\bQa\b/g, 'QA')
export const userInitials = (user: User) => user.display_name.trim().split(/\s+/).slice(0, 2).map((part) => part[0]).join('').toUpperCase() || user.username.slice(0, 1).toUpperCase()

export default function AccountMenu({ user, onProfile, onSignOut, signingOut }: {
  user: User; onProfile: () => void; onSignOut: () => Promise<void>; signingOut: boolean
}) {
  const [open, setOpen] = useState(false)
  const motion = useMotion()
  const container = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open) return
    function outside(event: PointerEvent) {
      if (event.target instanceof Node && !container.current?.contains(event.target)) setOpen(false)
    }
    function escape(event: KeyboardEvent) {
      if (event.key === 'Escape') { setOpen(false); trigger.current?.focus() }
    }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('keydown', escape)
    }
  }, [open])

  return <div className="account-control" ref={container} onBlur={(event) => {
    if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false)
  }}>
    <button ref={trigger} className="account-trigger" aria-label={`Account options for ${user.display_name}`} aria-expanded={open} aria-controls="account-options" onClick={() => setOpen(!open)}>
      <span className="top-avatar" aria-hidden="true">{userInitials(user)}</span>
      <svg className="account-chevron" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="m4 6 4 4 4-4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" /></svg>
    </button>
    {open && <section className="account-popover" id="account-options" aria-label="Your account">
      <div className="account-summary"><span className="avatar" aria-hidden="true">{userInitials(user)}</span><div><strong>{user.display_name}</strong><span>@{user.username}</span><small>{roleLabel(user.role)}</small></div></div>
      <div className="account-actions">
        <button aria-pressed={motion.enabled} onClick={motion.toggle}><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="m8 5 11 7-11 7Z" /></svg>Motion effects <span className="motion-preference">{motion.enabled ? 'On' : 'Off'}</span></button>
        <button onClick={() => { trigger.current?.focus(); setOpen(false); onProfile() }}><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="8" r="3.5" /><path d="M5 21v-2a7 7 0 0 1 14 0v2" /></svg>View profile</button>
        <button className="account-signout" disabled={signingOut} onClick={() => { void onSignOut() }}><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M10 4H5v16h5M9 12h12m-4-4 4 4-4 4" /></svg>{signingOut ? 'Signing out…' : 'Sign out'}</button>
      </div>
    </section>}
  </div>
}

export function ProfileDialog({ user, onClose }: { user: User; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const previousFocus = document.activeElement
    const element = dialog.current
    element?.showModal()
    return () => {
      element?.close()
      if (previousFocus instanceof HTMLElement && previousFocus.isConnected) previousFocus.focus()
    }
  }, [])
  return <dialog ref={dialog} className="profile-dialog" aria-labelledby="profile-title" onCancel={onClose}>
    <div className="profile-header"><h2 id="profile-title">Your profile</h2><button className="profile-close" aria-label="Close profile" onClick={onClose} autoFocus>×</button></div>
    <div className="profile-identity"><span className="avatar" aria-hidden="true">{userInitials(user)}</span><div><strong>{user.display_name}</strong><span>{roleLabel(user.role)}</span></div></div>
    <dl className="profile-fields"><div><dt>Display name</dt><dd>{user.display_name}</dd></div><div><dt>Username</dt><dd>{user.username}</dd></div><div><dt>Assigned role</dt><dd>{roleLabel(user.role)}</dd></div></dl>
    <p className="profile-note">Your assigned role determines which actions you can perform in SteriTrack.</p>
    <div className="profile-footer"><button className="button button-primary" onClick={onClose}>Done</button></div>
  </dialog>
}
