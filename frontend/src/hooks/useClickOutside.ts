import { useEffect } from 'react'
import type { RefObject } from 'react'

/** Calls `handler` on pointer-down outside every supplied element ref. */
export function useClickOutside(refs: RefObject<HTMLElement | null>[], handler: () => void, active = true) {
  useEffect(() => {
    if (!active) return
    const onPointerDown = (event: MouseEvent | TouchEvent) => {
      const target = event.target as Node | null
      if (!target) return
      const inside = refs.some((ref) => ref.current && ref.current.contains(target))
      if (!inside) handler()
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') handler()
    }
    document.addEventListener('mousedown', onPointerDown)
    document.addEventListener('touchstart', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onPointerDown)
      document.removeEventListener('touchstart', onPointerDown)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [refs, handler, active])
}
