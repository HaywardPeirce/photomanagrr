import { UserRound } from 'lucide-react'

const SIZES = {
  sm: { box: 'h-9 w-9', icon: 'h-5 w-5' },
  lg: { box: 'h-20 w-20', icon: 'h-9 w-9' },
}

/** A person's profile picture, or a placeholder icon until a face box is
 *  drawn for them. */
export function PersonAvatar({ url, size = 'sm' }: { url?: string | null; size?: keyof typeof SIZES }) {
  const { box, icon } = SIZES[size]
  if (url) {
    return <img src={url} alt="" className={`${box} shrink-0 rounded-full object-cover`} />
  }
  return (
    <span
      className={`${box} flex shrink-0 items-center justify-center rounded-full bg-gray-100 text-gray-400 dark:bg-gray-800 dark:text-gray-500`}
    >
      <UserRound className={icon} strokeWidth={1.75} />
    </span>
  )
}
