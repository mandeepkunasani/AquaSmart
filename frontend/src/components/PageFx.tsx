import { useEffect } from 'react'
import { useLocation } from 'react-router-dom'

/**
 * Light entry animations: the page slides in on every route change, and sections and cards
 * fade up as they scroll into view. Uses the Web Animations API, so nothing is left hidden
 * if an animation is skipped. Turned off for people who ask for reduced motion.
 */
const seen = new WeakSet<Element>()
const reduced = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
const FRAMES: Keyframe[] = [{ opacity: 0, transform: 'translateY(18px)' }, { opacity: 1, transform: 'none' }]

export default function PageFx() {
  const { pathname } = useLocation()
  useEffect(() => {
    if (reduced() || typeof IntersectionObserver === 'undefined') return
    const root = document.getElementById('root')
    const page = (document.querySelector('main') || root?.firstElementChild) as HTMLElement | null
    page?.animate?.([{ opacity: 0, transform: 'translateY(10px)' }, { opacity: 1, transform: 'none' }], { duration: 380, easing: 'cubic-bezier(.2,.7,.2,1)' })

    const io = new IntersectionObserver((entries) => {
      let i = 0
      for (const e of entries) if (e.isIntersecting) {
        io.unobserve(e.target)
        ;(e.target as HTMLElement).animate?.(FRAMES, { duration: 520, delay: Math.min(i++ * 70, 280), easing: 'cubic-bezier(.2,.7,.2,1)', fill: 'backwards' })
      }
    }, { rootMargin: '0px 0px -8% 0px' })
    const tag = () => {
      document.querySelectorAll('section, .card').forEach((el) => {
        if (seen.has(el) || el.closest('[role=dialog], .fixed')) return
        seen.add(el)
        // only animate things that arrive below the fold; what's already on screen rides the page animation
        if (el.getBoundingClientRect().top > window.innerHeight * 0.9) io.observe(el)
      })
    }
    tag()
    const mo = new MutationObserver(() => tag())
    if (root) mo.observe(root, { childList: true, subtree: true })
    return () => { io.disconnect(); mo.disconnect() }
  }, [pathname])
  return null
}
