import type { Metadata } from 'next'
import './styles.css'
import { Providers } from './providers'

export const metadata: Metadata = {
  title: 'QuantEdge',
  description: 'Safety-first algorithmic trading workspace',
}

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang='en' className='dark'>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  )
}
