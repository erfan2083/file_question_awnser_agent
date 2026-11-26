import React, { useState } from 'react';
import { useQuery, useQueryClient } from 'react-query';
import { useNavigate } from 'react-router-dom';
import { Check, GraduationCap, RotateCw, Trash2 } from 'lucide-react';
import { documentsApi, learningApi } from '../services/api';
import { useWorkspace } from '../context/WorkspaceContext';
import { useToast } from '../context/ToastContext';

const LearningPage = () => {
  const { activeWorkspace } = useWorkspace();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [selectedDocs, setSelectedDocs] = useState([]);
  const [generating, setGenerating] = useState(false);
  const [activeSet, setActiveSet] = useState(null);
  const [tab, setTab] = useState('summary');
  const [cardIdx, setCardIdx] = useState(0);
  const [flipped, setFlipped] = useState(false);
  const [quizAnswers, setQuizAnswers] = useState({});
  const [quizResult, setQuizResult] = useState(null);

  const { data: readyDocs = [] } = useQuery(
    ['ready-docs', activeWorkspace?.id],
    () =>
      documentsApi
        .list({ workspace_id: activeWorkspace?.id, status: 'READY' })
        .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || [])),
    { enabled: Boolean(activeWorkspace?.id) }
  );

  const { data: studySets = [] } = useQuery(
    ['study-sets', activeWorkspace?.id],
    () =>
      learningApi
        .list({ workspace_id: activeWorkspace?.id })
        .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || [])),
    {
      enabled: Boolean(activeWorkspace?.id),
      onSuccess: (list) => {
        if (!activeSet && list.length > 0) setActiveSet(list[0]);
      },
    }
  );

  const handleGenerate = async () => {
    if (!activeWorkspace || readyDocs.length === 0) return;
    setGenerating(true);
    try {
      const res = await learningApi.generate({
        workspace_id: activeWorkspace.id,
        document_ids: selectedDocs.length ? selectedDocs : [readyDocs[0].id],
      });
      setActiveSet(res.data);
      setCardIdx(0);
      setFlipped(false);
      setQuizResult(null);
      setQuizAnswers({});
      queryClient.invalidateQueries('study-sets');
      showToast('Smart Learning pack created!', 'success');
    } catch (err) {
      showToast(err.response?.data?.error || 'Generation failed', 'error');
    } finally {
      setGenerating(false);
    }
  };

  const handleSubmitQuiz = async () => {
    if (!activeSet) return;
    try {
      const res = await learningApi.submitQuiz(activeSet.id, quizAnswers);
      setQuizResult(res.data);
      queryClient.invalidateQueries('study-sets');
      showToast(`Quiz graded: ${res.data.score}%`, 'success');
    } catch {
      showToast('Quiz submission failed.', 'error');
    }
  };

  const handleToggleMastered = async (card) => {
    const res = await learningApi.updateFlashcard(activeSet.id, card.id, !card.mastered);
    setActiveSet(res.data);
  };

  const cards = activeSet?.flashcards || [];
  const currentCard = cards[cardIdx];

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Smart Learning Studio</h1>
          <p className="page-subtitle">
            Convert documents into educational summaries, flashcards, practice questions, and interactive quizzes
          </p>
        </div>
        <button className="btn btn-primary" onClick={handleGenerate} disabled={generating || readyDocs.length === 0}>
          <GraduationCap size={16} /> {generating ? 'Generating...' : 'Generate Study Pack'}
        </button>
      </div>

      {readyDocs.length > 0 && (
        <div className="card" style={{ marginBottom: '1rem', padding: '0.75rem 1rem' }}>
          <div className="form-label" style={{ marginBottom: '0.35rem' }}>Select source documents</div>
          <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
            {readyDocs.map((d) => {
              const active = selectedDocs.includes(d.id);
              return (
                <button
                  key={d.id}
                  className={`pill ${active ? 'active' : ''}`}
                  onClick={() =>
                    setSelectedDocs((prev) => (active ? prev.filter((x) => x !== d.id) : [...prev, d.id]))
                  }
                >
                  {d.title}
                </button>
              );
            })}
          </div>
        </div>
      )}

      <div className="split-layout">
        <div className="card">
          <div className="card-title" style={{ marginBottom: '0.6rem' }}>Study Packs</div>
          {studySets.length === 0 ? (
            <div className="text-muted" style={{ fontSize: '0.84rem' }}>No study packs yet.</div>
          ) : (
            studySets.map((s) => (
              <div
                key={s.id}
                onClick={() => {
                  setActiveSet(s);
                  setCardIdx(0);
                  setFlipped(false);
                  setQuizResult(null);
                  setQuizAnswers({});
                }}
                className={`selectable-item ${activeSet?.id === s.id ? 'active' : ''}`}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                }}
              >
                <span style={{ fontSize: '0.83rem', fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {s.title}
                </span>
                <button
                  className="btn btn-ghost btn-sm"
                  onClick={async (e) => {
                    e.stopPropagation();
                    await learningApi.delete(s.id);
                    if (activeSet?.id === s.id) setActiveSet(null);
                    queryClient.invalidateQueries('study-sets');
                  }}
                >
                  <Trash2 size={13} />
                </button>
              </div>
            ))
          )}
        </div>

        <div>
          {!activeSet ? (
            <div className="card empty-state">
              <h3>Generate a Study Pack</h3>
              {readyDocs.length === 0 ? (
                <>
                  <p>Upload and index at least one Ready document before generating flashcards and quizzes.</p>
                  <button
                    className="btn btn-secondary btn-sm"
                    style={{ marginTop: '0.75rem' }}
                    onClick={() => navigate('/documents')}
                  >
                    Manage &amp; Upload Documents
                  </button>
                </>
              ) : (
                <p>Select documents above and click Generate Study Pack.</p>
              )}
            </div>
          ) : (
            <div className="card">
              <div className="tab-bar">
                <button className={`tab-btn ${tab === 'summary' ? 'active' : ''}`} onClick={() => setTab('summary')}>
                  Summary & Takeaways
                </button>
                <button className={`tab-btn ${tab === 'flashcards' ? 'active' : ''}`} onClick={() => setTab('flashcards')}>
                  Flashcards ({cards.length})
                </button>
                <button className={`tab-btn ${tab === 'practice' ? 'active' : ''}`} onClick={() => setTab('practice')}>
                  Practice Q&A
                </button>
                <button className={`tab-btn ${tab === 'quiz' ? 'active' : ''}`} onClick={() => setTab('quiz')}>
                  Interactive Quiz ({(activeSet.quiz_questions || []).length})
                </button>
              </div>

              {tab === 'summary' && (
                <div>
                  <h3 style={{ marginBottom: '0.5rem' }}>Educational Summary</h3>
                  <p style={{ whiteSpace: 'pre-wrap', marginBottom: '1rem' }}>{activeSet.educational_summary}</p>
                  <h4 style={{ marginBottom: '0.4rem' }}>Key Takeaways</h4>
                  <ul style={{ paddingInlineStart: '1.2rem', marginBottom: '1rem' }}>
                    {(activeSet.key_takeaways || []).map((k, i) => <li key={i}>{k}</li>)}
                  </ul>
                  {(activeSet.simplified_explanations || []).length > 0 && (
                    <>
                      <h4 style={{ marginBottom: '0.4rem' }}>Simplified Concept Breakdown</h4>
                      <div className="grid-2">
                        {activeSet.simplified_explanations.map((ex, i) => (
                          <div key={i} className="surface-subtle" style={{ padding: '0.75rem' }}>
                            <strong>{ex.concept}</strong>
                            <p style={{ fontSize: '0.84rem', marginTop: '0.25rem' }}>{ex.simple_explanation}</p>
                            {ex.analogy && <small className="text-primary-accent">Analogy: {ex.analogy}</small>}
                          </div>
                        ))}
                      </div>
                    </>
                  )}
                </div>
              )}

              {tab === 'flashcards' && currentCard && (
                <div style={{ textAlign: 'center', padding: '1rem 0' }}>
                  <div className="text-muted" style={{ marginBottom: '0.6rem', fontSize: '0.84rem' }}>
                    Card {cardIdx + 1} of {cards.length} •{' '}
                    {currentCard.mastered ? 'Mastered ✓' : 'In Review'}
                  </div>
                  <div
                    onClick={() => setFlipped((f) => !f)}
                    style={{
                      minHeight: 190,
                      padding: '2rem 1.5rem',
                      borderRadius: '18px',
                      border: flipped ? '2px solid var(--primary)' : '1px solid var(--border-strong)',
                      background: flipped ? 'var(--primary-soft)' : 'var(--bg-elevated)',
                      cursor: 'pointer',
                      display: 'flex',
                      flexDirection: 'column',
                      justifyContent: 'center',
                      alignItems: 'center',
                      maxWidth: 560,
                      margin: '0 auto 1rem',
                      transition: 'background 0.22s var(--ease-apple), border-color 0.22s var(--ease-apple)',
                    }}
                  >
                    <small className="text-muted" style={{ marginBottom: '0.4rem' }}>
                      {flipped ? 'ANSWER (click to flip)' : 'PROMPT (click to reveal answer)'}
                    </small>
                    <div style={{ fontSize: '1.05rem', fontWeight: 600 }}>
                      {flipped ? currentCard.back : currentCard.front}
                    </div>
                    {currentCard.source && (
                      <small className="text-primary-accent" style={{ marginTop: '0.75rem' }}>{currentCard.source}</small>
                    )}
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'center', gap: '0.6rem' }}>
                    <button
                      className="btn btn-secondary btn-sm"
                      onClick={() => {
                        setFlipped(false);
                        setCardIdx((i) => Math.max(0, i - 1));
                      }}
                      disabled={cardIdx === 0}
                    >
                      Previous
                    </button>
                    <button className="btn btn-secondary btn-sm" onClick={() => setFlipped((f) => !f)}>
                      <RotateCw size={13} /> Flip
                    </button>
                    <button className="btn btn-primary btn-sm" onClick={() => handleToggleMastered(currentCard)}>
                      <Check size={13} /> {currentCard.mastered ? 'Unmark Mastered' : 'Mark Mastered'}
                    </button>
                    <button
                      className="btn btn-secondary btn-sm"
                      onClick={() => {
                        setFlipped(false);
                        setCardIdx((i) => Math.min(cards.length - 1, i + 1));
                      }}
                      disabled={cardIdx >= cards.length - 1}
                    >
                      Next
                    </button>
                  </div>
                </div>
              )}

              {tab === 'practice' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
                  {(activeSet.practice_questions || []).map((pq, i) => (
                    <details key={i} className="surface-subtle" style={{ padding: '0.75rem' }}>
                      <summary style={{ fontWeight: 600, cursor: 'pointer' }}>
                        Q{i + 1}: {pq.question}
                      </summary>
                      <p className="text-secondary" style={{ marginTop: '0.5rem' }}>{pq.model_answer}</p>
                    </details>
                  ))}
                </div>
              )}

              {tab === 'quiz' && (
                <div>
                  {(activeSet.quiz_questions || []).map((q, qIdx) => {
                    const qid = String(q.id || qIdx + 1);
                    return (
                      <div key={qid} className="surface-subtle" style={{ marginBottom: '1rem', padding: '0.85rem' }}>
                        <div style={{ fontWeight: 600, marginBottom: '0.5rem' }}>
                          {qIdx + 1}. {q.question}
                        </div>
                        {(q.options || []).map((opt, oIdx) => (
                          <label key={oIdx} style={{ display: 'flex', gap: '0.45rem', marginBottom: '0.3rem', cursor: 'pointer' }}>
                            <input
                              type="radio"
                              name={`quiz-${qid}`}
                              checked={Number(quizAnswers[qid]) === oIdx}
                              onChange={() => setQuizAnswers({ ...quizAnswers, [qid]: oIdx })}
                            />
                            <span>{opt}</span>
                          </label>
                        ))}
                      </div>
                    );
                  })}
                  <button className="btn btn-primary" onClick={handleSubmitQuiz}>Submit Quiz</button>

                  {quizResult && (
                    <div className="highlight-banner" style={{ marginTop: '1rem', padding: '1rem' }}>
                      <strong>Score: {quizResult.score}%</strong> ({quizResult.correct_answers}/{quizResult.total_questions} correct)
                      {(quizResult.answers_detail || []).map((d, i) => (
                        <div key={i} style={{ marginTop: '0.45rem', fontSize: '0.83rem' }}>
                          <span className={`badge ${d.is_correct ? 'badge-success' : 'badge-danger'}`}>
                            {d.is_correct ? 'Correct' : 'Incorrect'}
                          </span>{' '}
                          {d.question} — {d.explanation}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default LearningPage;
