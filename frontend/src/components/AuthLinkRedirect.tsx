import { useEffect } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'

/**
 * Safety net for email links. If Supabase can't use the redirect we asked for (its Site URL /
 * Redirect URLs list doesn't include it), it sends the person to the Site URL instead, with the
 * link's token attached, which could be "/" or "/login". Whatever page that is, detect a signup
 * or recovery link here and forward it to the right page with the token intact.
 */
export function AuthLinkRedirect() {
  const location = useLocation()
  const navigate = useNavigate()

  useEffect(() => {
    if (location.pathname === '/confirm-email' || location.pathname === '/reset-password') return
    const query = new URLSearchParams(location.search)
    const hash = new URLSearchParams(location.hash.replace(/^#/, ''))
    const hasToken = query.has('token_hash') || hash.has('access_token') || hash.has('error_code')
    const type = query.get('type') ?? hash.get('type')
    if (!hasToken) return
    const target = type === 'recovery' ? '/reset-password' : type === 'signup' || type === 'email' ? '/confirm-email' : null
    if (target) navigate(`${target}${location.search}${location.hash}`, { replace: true })
  }, [location, navigate])

  return null
}
