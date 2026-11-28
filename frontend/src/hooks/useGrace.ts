import { useEffect, useState } from 'react'

/** True while `active`, and for `ms` more after it turns false (covers work that starts just after). */
export function useGrace(active: boolean, ms: number): boolean {
  const [grace, setGrace] = useState(false)
  useEffect(() => {
    if (active) {
      setGrace(true)
      return
    }
    const t = setTimeout(() => setGrace(false), ms)
    return () => clearTimeout(t)
  }, [active, ms])
  return active || grace
}