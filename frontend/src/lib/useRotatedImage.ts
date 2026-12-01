import { useEffect, useState } from 'react'

export interface RotatedImage {
  url: string
  width: number
  height: number
}

const MAX_DIM = 1200

/** The image at `url` turned by `turns` quarter turns clockwise, as a
 *  preview-sized object URL (the original URL when not turned). Null until
 *  loaded. Crop coordinates are fractions of this image, which is exactly
 *  what the backend crops after it rotates. */
export function useRotatedImage(url: string, turns: number): RotatedImage | null {
  const [result, setResult] = useState<RotatedImage | null>(null)

  useEffect(() => {
    setResult(null)
    let cancelled = false
    let objectUrl: string | null = null
    const img = new Image()
    img.onload = () => {
      if (turns === 0) {
        setResult({ url, width: img.naturalWidth, height: img.naturalHeight })
        return
      }
      const scale = Math.min(1, MAX_DIM / Math.max(img.naturalWidth, img.naturalHeight))
      const w = Math.max(1, Math.round(img.naturalWidth * scale))
      const h = Math.max(1, Math.round(img.naturalHeight * scale))
      const sideways = turns % 2 === 1
      const canvas = document.createElement('canvas')
      canvas.width = sideways ? h : w
      canvas.height = sideways ? w : h
      const ctx = canvas.getContext('2d')
      if (!ctx) return
      ctx.translate(canvas.width / 2, canvas.height / 2)
      ctx.rotate((turns * Math.PI) / 2)
      ctx.drawImage(img, -w / 2, -h / 2, w, h)
      canvas.toBlob((blob) => {
        if (!blob || cancelled) return
        objectUrl = URL.createObjectURL(blob)
        setResult({ url: objectUrl, width: canvas.width, height: canvas.height })
      }, 'image/jpeg', 0.9)
    }
    img.src = url
    return () => {
      cancelled = true
      img.onload = null
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [url, turns])

  return result
}
