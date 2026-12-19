import { useEffect } from 'react'
import { useLocation } from 'react-router-dom'

/**
 * Entry animations: the page rises in on every route change, and sections and cards slide up
 * and fade in, staggered, both on load and as they scroll into view. Uses the Web Animations API,
 * so nothing is left hidden if an animation is skipped. For reduced-motion users it only fades.
 */
const seen = new WeakSet<Element>()
const EASE = 'cubic-bezier(.16,1,.3,1)'

export default function PageFx() {
  const { pathname } = useLocation()
  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined' || !document.body.animate) return
    const calm = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    const frames: Keyframe[] = calm
      ? [{ opacity: 0 }, { opacity: 1 }]
      : [{ opacity: 0, transform: 'translateY(48px) scale(.97)' }, { opacity: 1, transform: 'none' }]
    const play = (el: Element, delay: number) =>
      (el as HTMLElement).animate(frames, { duration: calm ? 500 : 850, delay, easing: EASE, fill: 'backwards' })

    const root = document.getElementById('root')
    const page = (document.querySelector('main') || root?.firstElementChild) as HTMLElement | null
    page?.animate(calm ? [{ opacity: 0 }, { opacity: 1 }] : [{ opacity: 0, transform: 'translateY(28px)' }, { opacity: 1, transform: 'none' }], { duration: 600, easing: EASE })

    const io = new IntersectionObserver((entries) => {
      let i = 0
      for (const e of entries) if (e.isIntersecting) { io.unobserve(e.target); play(e.target, Math.min(i++ * 90, 450)) }
    }, { rootMargin: '0px 0px -6% 0px' })
    let n = 0
    const tag = () => {
      let batch = 0
      document.querySelectorAll('section, .card, [data-fx]').forEach((el) => {
        if (seen.has(el) || el.closest('[role=dialog], .fixed')) return
        seen.add(el)
        const r = el.getBoundingClientRect()
        if (r.top < window.innerHeight && r.bottom > 0) play(el, 120 + Math.min(batch++ * 90, 540) + (n ? 0 : 150))
        else io.observe(el)
      })
      n++
    }
    tag()
    const mo = new MutationObserver(() => tag())
    if (root) mo.observe(root, { childList: true, subtree: true })
    return () => { io.disconnect(); mo.disconnect() }
  }, [pathname])
  return null
}
