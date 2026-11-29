import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { Building2, Check, Pencil, Plus, Search, Trash2, X } from 'lucide-react'
import { api, ApiError } from '../lib/api'

/**
 * The "Departments" tab of Manage Courses: list, add, rename / re-code, delete.
 * Talks to /api/departments (see backend/app/routers/departments.py). It reuses the mc-* styles of the
 * course table so both tabs look the same.
 */

type DepartmentRow = {
  id: string
  name: string
  code: string | null
  course_count: number
  can_delete: boolean
}

type Modal = { type: 'add' } | { type: 'edit'; department: DepartmentRow } | { type: 'delete'; department: DepartmentRow } | null

type Props = {
  /** Called after any add / edit / delete so the Courses tab's department lists are reloaded. */
  onChanged: () => void
  onNotify: (message: string) => void
}

const messageOf = (error: unknown, fallback: string) => (error instanceof ApiError ? error.message : fallback)

export default function DepartmentsPanel({ onChanged, onNotify }: Props) {
  const [rows, setRows] = useState<DepartmentRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [modal, setModal] = useState<Modal>(null)
  const [form, setForm] = useState({ name: '', code: '' })
  const [formError, setFormError] = useState('')
  const [saving, setSaving] = useState(false)

  async function load() {
    setLoading(true)
    setError('')
    try {
      setRows(await api<DepartmentRow[]>('/api/departments/admin/overview'))
    } catch (err) {
      setError(messageOf(err, 'Could not load departments. Please try again.'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const visible = useMemo(() => {
    const term = search.trim().toLowerCase()
    return term
      ? rows.filter((row) => row.name.toLowerCase().includes(term) || (row.code ?? '').toLowerCase().includes(term))
      : rows
  }, [rows, search])

  function open(next: Modal) {
    setFormError('')
    setForm(next?.type === 'edit' ? { name: next.department.name, code: next.department.code ?? '' } : { name: '', code: '' })
    setModal(next)
  }

  const close = () => {
    setModal(null)
    setFormError('')
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!modal || modal.type === 'delete') return
    setSaving(true)
    setFormError('')
    const body = { name: form.name.trim(), code: form.code.trim() || undefined }
    try {
      if (modal.type === 'add') {
        const created = await api<DepartmentRow>('/api/departments', { method: 'POST', body })
        setRows((current) => [...current, created].sort((a, b) => a.name.localeCompare(b.name)))
        onNotify('Department added')
      } else {
        // an emptied code box means "leave the code as it is"
        const updated = await api<DepartmentRow>(`/api/departments/${modal.department.id}`, {
          method: 'PATCH',
          body: { name: body.name, ...(body.code ? { code: body.code } : {}) },
        })
        setRows((current) => current.map((row) => (row.id === updated.id ? updated : row)).sort((a, b) => a.name.localeCompare(b.name)))
        onNotify('Department updated')
      }
      onChanged()
      close()
    } catch (err) {
      setFormError(messageOf(err, 'Could not save the department. Please try again.'))
    } finally {
      setSaving(false)
    }
  }

  async function remove() {
    if (modal?.type !== 'delete') return
    setSaving(true)
    setFormError('')
    try {
      await api(`/api/departments/${modal.department.id}`, { method: 'DELETE' })
      setRows((current) => current.filter((row) => row.id !== modal.department.id))
      onNotify('Department removed')
      onChanged()
      close()
    } catch (err) {
      setFormError(messageOf(err, 'Could not delete the department. Please try again.'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <>
      <section className="mc-toolbar mc-toolbar-departments" aria-label="Filter departments">
        <label className="mc-search">
          <Search size={18} aria-hidden="true" />
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search departments..."
            aria-label="Search departments"
          />
        </label>
        <div className="mc-toolbar-count">
          <strong>{visible.length}</strong>
          <span>departments</span>
        </div>
        <button type="button" className="ad-btn ad-btn-primary mc-add-button" onClick={() => open({ type: 'add' })}>
          <Plus size={17} aria-hidden="true" />
          Add Department
        </button>
      </section>

      <section className="mc-table-card" aria-label="All departments">
        <div className="mc-table-heading">
          <div>
            <h2>All Departments</h2>
            <p>Courses are grouped under these departments.</p>
          </div>
          <span className="mc-total-pill">{rows.length} total</span>
        </div>

        {loading ? (
          <div className="mc-empty" role="status">
            <Building2 size={28} aria-hidden="true" />
            <strong>Loading departments…</strong>
          </div>
        ) : error ? (
          <div className="mc-load-error" role="alert">
            <strong>Unable to load departments</strong>
            <span>{error}</span>
            <button type="button" className="mc-retry-button" onClick={() => void load()}>Try again</button>
          </div>
        ) : visible.length === 0 ? (
          <div className="mc-empty">
            <Building2 size={28} aria-hidden="true" />
            <strong>{rows.length === 0 ? 'No departments yet' : 'No departments found'}</strong>
            <span>{rows.length === 0 ? 'Add the first department with the button above.' : 'Try a different search.'}</span>
          </div>
        ) : (
          <div className="mc-table-scroll">
            <table className="mc-table">
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Department Name</th>
                  <th>Courses</th>
                  <th className="mc-actions-heading">Actions</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((row) => (
                  <tr key={row.id}>
                    <td><strong className="mc-course-code">{row.code ?? '—'}</strong></td>
                    <td><strong className="mc-course-name">{row.name}</strong></td>
                    <td>{row.course_count}</td>
                    <td>
                      <div className="mc-row-actions">
                        <button type="button" className="mc-icon-action mc-edit-action" onClick={() => open({ type: 'edit', department: row })} aria-label={`Edit ${row.name}`} title="Edit department">
                          <Pencil size={15} aria-hidden="true" />
                          <span>Edit</span>
                        </button>
                        <button type="button" className="mc-icon-action mc-delete-action" onClick={() => open({ type: 'delete', department: row })} aria-label={`Delete ${row.name}`} title="Delete department">
                          <Trash2 size={15} aria-hidden="true" />
                          <span>Delete</span>
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {modal && (
        <div className="mc-overlay" onMouseDown={(event) => event.target === event.currentTarget && close()}>
          {modal.type === 'delete' ? (
            <section className="mc-dialog mc-delete-dialog" role="dialog" aria-modal="true" aria-labelledby="dp-delete-title">
              <div className="mc-dialog-icon mc-delete-dialog-icon"><Trash2 size={22} aria-hidden="true" /></div>
              <button type="button" className="mc-dialog-close" onClick={close} aria-label="Close dialog"><X size={19} /></button>
              <h2 id="dp-delete-title">Delete department?</h2>
              <p>Are you sure you want to delete <strong>{modal.department.name}</strong>? This action cannot be undone.</p>
              {!modal.department.can_delete && (
                <p className="mc-form-error" role="alert">
                  This department has {modal.department.course_count} course{modal.department.course_count === 1 ? '' : 's'}, so it can't be deleted.
                  Move them to another department (Courses tab → Edit) or delete them first.
                </p>
              )}
              {formError && <p className="mc-form-error" role="alert">{formError}</p>}
              <div className="mc-dialog-actions">
                <button type="button" className="mc-modal-button mc-modal-secondary" onClick={close}>Cancel</button>
                <button type="button" className="mc-modal-button mc-modal-danger" disabled={saving || !modal.department.can_delete} onClick={() => void remove()}>
                  <Trash2 size={16} aria-hidden="true" /> Delete Department
                </button>
              </div>
            </section>
          ) : (
            <section className="mc-dialog" role="dialog" aria-modal="true" aria-labelledby="dp-form-title">
              <div className="mc-dialog-header">
                <div className="mc-dialog-heading-icon"><Building2 size={21} aria-hidden="true" /></div>
                <div>
                  <h2 id="dp-form-title">{modal.type === 'add' ? 'Add New Department' : 'Edit Department'}</h2>
                  <p>{modal.type === 'add' ? 'Courses can then be filed under it.' : 'Rename it or change its short code.'}</p>
                </div>
                <button type="button" className="mc-dialog-close" onClick={close} aria-label="Close dialog"><X size={19} /></button>
              </div>
              <form className="mc-course-form" onSubmit={save}>
                <label className="mc-field">
                  <span>Department Name</span>
                  <input required minLength={2} maxLength={100} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} placeholder="e.g. Computer Science and Engineering" autoFocus />
                </label>
                <label className="mc-field">
                  <span>Code {modal.type === 'add' && <em className="mc-optional">(optional, made from the name if empty)</em>}</span>
                  <input maxLength={20} value={form.code} onChange={(event) => setForm({ ...form, code: event.target.value.toUpperCase() })} placeholder="e.g. CSE" />
                </label>
                {formError && <p className="mc-form-error" role="alert">{formError}</p>}
                <div className="mc-dialog-actions">
                  <button type="button" className="mc-modal-button mc-modal-secondary" onClick={close}>Cancel</button>
                  <button type="submit" className="mc-modal-button mc-modal-primary" disabled={saving}>
                    {modal.type === 'add' ? <Plus size={16} aria-hidden="true" /> : <Check size={16} aria-hidden="true" />}
                    {saving ? 'Saving…' : modal.type === 'add' ? 'Add Department' : 'Save Changes'}
                  </button>
                </div>
              </form>
            </section>
          )}
        </div>
      )}
    </>
  )
}
