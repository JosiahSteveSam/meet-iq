import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { ApiError } from './api/client'
import { AppShell } from './components/AppShell'
import { NotFound } from './components/NotFound'
import { AssistantPage } from './features/assistant/AssistantPage'
import { RecordPage } from './features/record/RecordPage'
import { MeetingPage } from './features/meeting-detail/MeetingPage'
import { LibraryPage } from './features/meetings/LibraryPage'
import './index.css'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Retry only transient failures; 4xx answers are final.
      retry: (count, error) => count < 2 && (!(error instanceof ApiError) || error.retryable),
      refetchOnWindowFocus: false,
    },
  },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route element={<AppShell />}>
            <Route index element={<LibraryPage />} />
            <Route path="meetings/:id" element={<MeetingPage />} />
            <Route path="assistant" element={<AssistantPage />} />
            <Route path="assistant/:sessionId" element={<AssistantPage />} />
            <Route path="record" element={<RecordPage />} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)
