/**
 * Shows one evaluation: polls /api/results/{id} every 3 seconds until it is completed or failed,
 * then shows the verdict, final score, the four judge scores with their reasoning, and the
 * sentence heatmap. Also exports the result as PDF (jsPDF), JSON or CSV.
 */
import { useEffect, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import { diffWords } from 'diff';
import { Copy, Check, Download, ChevronDown, ChevronRight, FileSpreadsheet, FileJson, FileText, RefreshCw } from 'lucide-react';
import jsPDF from 'jspdf';
import autoTable from 'jspdf-autotable';
import { API_BASE } from './config';
import SentenceHeatmap from './SentenceHeatmap';

const AnimatedScore = ({ targetScore }) => {
  const [score, setScore] = useState(0);

  useEffect(() => {
    const duration = 1500; // 1.5s
    const startTime = performance.now();
    let frameId;
    
    const animate = (currentTime) => {
      const elapsed = currentTime - startTime;
      const progress = Math.min(elapsed / duration, 1);
      const ease = 1 - Math.pow(1 - progress, 4);
      setScore(Math.floor(targetScore * ease));
      
      if (progress < 1) {
        frameId = requestAnimationFrame(animate);
      }
    };
    
    frameId = requestAnimationFrame(animate);
    return () => cancelAnimationFrame(frameId);
  }, [targetScore]);

  return <span>{score}</span>;
};

const getConfidence = (score, reasoning) => {
  if (!reasoning) return { level: 'High', color: '#22c55e' };
  const hedgingWords = ['might', 'perhaps', 'could be', 'possibly', 'somewhat', 'partially', 'unclear', 'maybe', 'not entirely', 'seems', 'appears'];
  const lowerReasoning = reasoning.toLowerCase();
  
  const hasHedging = hedgingWords.some(word => lowerReasoning.includes(word));
  
  if (score === 3 || score === 2) {
    if (hasHedging) return { level: 'Low', color: '#ef4444' };
    return { level: 'Medium', color: '#f59e0b' };
  }
  
  if (hasHedging) return { level: 'Medium', color: '#f59e0b' };
  return { level: 'High', color: '#22c55e' };
};

const ConfidenceBadge = ({ score, reasoning }) => {
  const conf = getConfidence(score, reasoning);
  return (
    <div style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '0.7rem', background: 'var(--input-bg)', padding: '2px 8px', borderRadius: '12px', border: '1px solid var(--border-color)', marginLeft: '12px', verticalAlign: 'middle', fontWeight: '500' }}>
       <span style={{ width: '6px', height: '6px', borderRadius: '50%', backgroundColor: conf.color, boxShadow: `0 0 4px ${conf.color}` }}></span>
       <span style={{ color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.5px' }}>{conf.level} Conf</span>
    </div>
  );
};

const Results = ({ evaluationId, onBack, onReevaluate, onComplete }) => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [showRag, setShowRag] = useState(false);
  const [showDiff, setShowDiff] = useState(false);
  const [copied, setCopied] = useState(false);
  const [isExportMenuOpen, setIsExportMenuOpen] = useState(false);

  useEffect(() => {
    const handleClickOutside = (event) => {
      if (!event.target.closest('.results-export-dropdown')) {
        setIsExportMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  useEffect(() => {
    let intervalId;

    const fetchResult = async () => {
      try {
        const response = await fetch(`${API_BASE}/api/results/${evaluationId}`);
        if (!response.ok) throw new Error("Result not found");
        const json = await response.json();
        
        if (json.status === "completed" || json.status === "failed") {
          setData(json);
          setLoading(false);
          clearInterval(intervalId);
          onComplete?.(json);
        }
      } catch (err) {
        setError(err.message);
        setLoading(false);
        clearInterval(intervalId);
        onComplete?.(null);
      }
    };

    fetchResult(); // initial fetch
    intervalId = setInterval(fetchResult, 3000); // poll every 3s

    return () => clearInterval(intervalId);
  }, [evaluationId]);

  if (loading) {
    return (
      <div className="results-container loading">
        <div className="spinner"></div>
        <h2>AI Agents are evaluating the response...</h2>
        <p>Checking relevance, accuracy, completeness, and hallucination.</p>
      </div>
    );
  }

  if (error || data?.status === "failed" || data?.result?.error || !data?.result?.breakdown) {
    return (
      <div className="results-container">
        <h2>Evaluation Failed</h2>
        <p style={{ color: 'var(--text-secondary)' }}>
          {error || data?.result?.error || "Failed to retrieve evaluation results from the AI model. The API might have timed out or returned an invalid response."}
        </p>
        <button onClick={onBack} className="submit-btn secondary-btn" style={{marginTop: '2rem'}}>Go Back</button>
      </div>
    );
  }

  const { final_score, breakdown, rag_context, verdict, consolidated_reasoning, major_issues } = data.result;

  const handleCopy = () => {
    const md = `# AI Validation Report
**Score:** ${final_score}/100

## 1. Relevance (${breakdown.relevance.score}/5)
${breakdown.relevance.reasoning}

## 2. Accuracy (${breakdown.accuracy.score}/5)
${breakdown.accuracy.reasoning}

## 3. Completeness (${breakdown.completeness.score}/5)
${breakdown.completeness.reasoning}

## 4. Hallucination Penalty (${breakdown.hallucination.score}/5)
${breakdown.hallucination.reasoning}
`;

    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(md).then(() => {
        setCopied(true);
        setTimeout(() => setCopied(false), 2000);
      }).catch(err => console.error("Copy failed", err));
    } else {
      const textArea = document.createElement("textarea");
      textArea.value = md;
      textArea.style.top = "0";
      textArea.style.left = "0";
      textArea.style.position = "fixed";
      document.body.appendChild(textArea);
      textArea.focus();
      textArea.select();
      try {
        document.execCommand('copy');
        setCopied(true);
        setTimeout(() => setCopied(false), 2000);
      } catch (err) {
        console.error('Fallback: Oops, unable to copy', err);
      }
      document.body.removeChild(textArea);
    }
  };

  const handleDownloadJSON = () => {
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `evaluation-${data.id}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  const handleDownloadCSV = () => {
    const escapeCSV = (str) => `"${String(str).replace(/"/g, '""')}"`;
    const header = ["ID", "Status", "Final Score", "Question", "AI Response", "Reference Answer", "Source Context"];
    const row = [
      data.id, 
      data.status, 
      final_score, 
      data.question, 
      data.ai_response, 
      data.reference_answer || "", 
      data.source_document || ""
    ];
    
    const csvContent = header.join(",") + "\r\n" + row.map(escapeCSV).join(",");
    const blob = new Blob(["\uFEFF" + csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `evaluation-${data.id}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    setIsExportMenuOpen(false);
  };

  const handleDownloadPDF = () => {
    const doc = new jsPDF();
    
    // Header
    doc.setFillColor(30, 30, 30); 
    doc.rect(0, 0, 210, 30, 'F');
    doc.setFontSize(20);
    doc.setTextColor(200, 255, 100);
    doc.setFont(undefined, 'bold');
    doc.text("Evaluation Validation Report", 14, 20);
    
    // Metadata Table
    autoTable(doc, {
      startY: 40,
      head: [["Evaluation ID", "Date", "Final Score", "Status"]],
      body: [[
        String(data.id),
        new Date(data.created_at).toLocaleDateString(),
        `${final_score} / 100`,
        String(data.status).toUpperCase()
      ]],
      theme: 'grid',
      headStyles: { fillColor: [50, 50, 50], textColor: [255, 255, 255] },
      bodyStyles: { textColor: String(data.status).toUpperCase() === 'PASS' ? [34, 197, 94] : String(data.status).toUpperCase() === 'FAIL' ? [220, 38, 38] : [0, 0, 0], fontStyle: 'bold' }
    });

    // Breakdown Table
    const bd = data.result?.breakdown || {};
    const breakdownCols = ["Metric", "Score", "Agent Reasoning"];
    const breakdownRows = [
      ["Accuracy", `${bd.accuracy?.score || 0}/5`, bd.accuracy?.reasoning || "N/A"],
      ["Relevance", `${bd.relevance?.score || 0}/5`, bd.relevance?.reasoning || "N/A"],
      ["Completeness", `${bd.completeness?.score || 0}/5`, bd.completeness?.reasoning || "N/A"],
      ["Hallucination", `${bd.hallucination?.score || 0}/5`, bd.hallucination?.reasoning || "N/A"]
    ];
    
    autoTable(doc, {
      startY: doc.lastAutoTable.finalY + 10,
      head: [breakdownCols],
      body: breakdownRows,
      styles: { fontSize: 9 },
      headStyles: { fillColor: [80, 80, 80], textColor: [255, 255, 255] },
      columnStyles: {
        0: { cellWidth: 30, fontStyle: 'bold' },
        1: { cellWidth: 20 },
        2: { cellWidth: 130 }
      }
    });
    
    let yPos = doc.lastAutoTable.finalY + 15;
    
    const addTextSection = (title, content) => {
      if (yPos > 270) { doc.addPage(); yPos = 20; }
      
      doc.setFontSize(12);
      doc.setTextColor(0, 0, 0);
      doc.setFont(undefined, 'bold');
      doc.text(title, 14, yPos);
      yPos += 7;
      
      doc.setFontSize(10);
      doc.setTextColor(60, 60, 60);
      doc.setFont(undefined, 'normal');
      const lines = doc.splitTextToSize(content || "N/A", 180);
      
      if (yPos + (lines.length * 5) > 280) {
        doc.addPage();
        yPos = 20;
      }
      
      doc.text(lines, 14, yPos);
      yPos += (lines.length * 5) + 10;
    };
    
    addTextSection("User Question:", data.question);
    addTextSection("AI Response:", data.ai_response);
    if (data.reference_answer) addTextSection("Reference Answer:", data.reference_answer);
    if (data.source_document) addTextSection("Source Context Provided:", "Yes");
    addTextSection("Final Verdict Reasoning:", consolidated_reasoning);

    if (bd.hallucination?.flagged_claims && bd.hallucination.flagged_claims.length > 0) {
      const claimsText = bd.hallucination.flagged_claims.map((fc, i) => 
        `[Claim ${i+1} - ${fc.status ? fc.status.toUpperCase() : 'FLAGGED'}]: "${fc.statement}" -> ${fc.explanation || ''}`
      ).join("\n\n");
      addTextSection("Detected Hallucinations & Questionable Claims:", claimsText);
    }
    
    // Add page numbers
    const pageCount = doc.internal.getNumberOfPages();
    for (let i = 1; i <= pageCount; i++) {
      doc.setPage(i);
      doc.setFontSize(8);
      doc.setTextColor(150, 150, 150);
      doc.text(`Page ${i} of ${pageCount}`, 196, 290, { align: 'right' });
    }
    
    doc.save(`evaluation_report_${data.id}.pdf`);
    setIsExportMenuOpen(false);
  };

  const renderDiff = () => {
    if (!data.reference_answer) return null;
    
    const diff = diffWords(data.reference_answer, data.ai_response);
    
    return (
      <div className="diff-viewer" style={{ marginTop: '2rem', padding: '1.5rem', background: 'var(--input-bg)', borderRadius: 'var(--radius)', border: '1px solid var(--input-border)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
          <h3 style={{ fontSize: '1.1rem', fontWeight: '600' }}>Textual Diff</h3>
          <span style={{ fontSize: '0.85rem', color: 'var(--text-secondary)' }}>Comparing AI Response to Reference Answer</span>
        </div>
        
        <div className="diff-content" style={{ fontSize: '0.95rem', lineHeight: '1.6', fontFamily: 'monospace', whiteSpace: 'pre-wrap' }}>
          {diff.map((part, index) => {
            const isAdded = part.added;
            const isRemoved = part.removed;
            let style = { padding: '0 2px', borderRadius: '3px' };
            
            if (isAdded) {
              style.backgroundColor = 'rgba(34, 197, 94, 0.15)';
              style.color = '#22c55e';
            } else if (isRemoved) {
              style.backgroundColor = 'rgba(239, 68, 68, 0.15)';
              style.color = '#ef4444';
              style.textDecoration = 'line-through';
            } else {
              style.color = 'var(--text-primary)';
            }
            
            return (
              <span key={index} style={style}>{part.value}</span>
            );
          })}
        </div>
        
        <div style={{ display: 'flex', gap: '1.5rem', marginTop: '1rem', fontSize: '0.8rem', fontWeight: '500' }}>
          <span style={{ color: '#ef4444' }}>■ Missing from AI Response</span>
          <span style={{ color: '#22c55e' }}>■ Added by AI Response</span>
        </div>
      </div>
    );
  };

  return (
    <div className="results-container">
      <div className="results-header" style={{ alignItems: 'flex-start' }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <h2>Evaluation Complete</h2>
            {(data.is_cached || data.cached) && (
              <span className="cache-badge" style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: '4px',
                padding: '4px 10px',
                borderRadius: '12px',
                fontSize: '0.75rem',
                fontWeight: '600',
                background: 'rgba(59, 130, 246, 0.15)',
                color: '#60a5fa',
                border: '1px solid rgba(59, 130, 246, 0.3)',
                letterSpacing: '0.3px'
              }}>
                ⚡ Cached Result
              </span>
            )}
          </div>
          <div style={{ display: 'flex', gap: '0.8rem', marginTop: '1rem' }}>
            <button onClick={handleCopy} className="secondary-btn" style={{ padding: '0.4rem 0.8rem', fontSize: '0.85rem', borderRadius: '6px', cursor: 'pointer', border: '1px solid var(--input-border)', background: 'var(--input-bg)', color: 'var(--text-primary)', display: 'flex', alignItems: 'center', gap: '6px' }}>
              {copied ? <Check size={14} /> : <Copy size={14} />} 
              {copied ? 'Copied!' : 'Copy as Markdown'}
            </button>
            {onReevaluate && (
              <button onClick={() => onReevaluate(data)} className="secondary-btn" style={{ padding: '0.4rem 0.8rem', fontSize: '0.85rem', borderRadius: '6px', cursor: 'pointer', border: '1px solid var(--input-border)', background: 'var(--input-bg)', color: 'var(--text-primary)', display: 'flex', alignItems: 'center', gap: '6px' }}>
                <RefreshCw size={14} /> Re-evaluate
              </button>
            )}
            <div className="results-export-dropdown" style={{ position: 'relative' }}>
              <button onClick={() => setIsExportMenuOpen(!isExportMenuOpen)} className="secondary-btn" style={{ padding: '0.4rem 0.8rem', fontSize: '0.85rem', borderRadius: '6px', cursor: 'pointer', border: '1px solid var(--input-border)', background: 'var(--input-bg)', color: 'var(--text-primary)', display: 'flex', alignItems: 'center', gap: '6px' }}>
                <Download size={14} /> Export <ChevronDown size={14} />
              </button>
              {isExportMenuOpen && (
                <div className="dropdown-menu" style={{
                  position: 'absolute', left: 0, top: '100%', marginTop: '4px',
                  background: 'var(--input-bg)', border: '1px solid var(--input-border)',
                  borderRadius: '6px', boxShadow: '0 4px 12px rgba(0,0,0,0.1)', zIndex: 10,
                  minWidth: '180px', overflow: 'hidden'
                }}>
                  <button 
                    onClick={handleDownloadCSV} 
                    style={{ width: '100%', padding: '0.6rem 1rem', textAlign: 'left', background: 'none', border: 'none', borderBottom: '1px solid var(--input-border)', color: 'var(--text-primary)', cursor: 'pointer', fontSize: '0.85rem', display: 'flex', alignItems: 'center', gap: '8px', whiteSpace: 'nowrap' }}
                  >
                    <FileSpreadsheet size={14} /> Export as CSV
                  </button>
                  <button 
                    onClick={handleDownloadJSON} 
                    style={{ width: '100%', padding: '0.6rem 1rem', textAlign: 'left', background: 'none', border: 'none', borderBottom: '1px solid var(--input-border)', color: 'var(--text-primary)', cursor: 'pointer', fontSize: '0.85rem', display: 'flex', alignItems: 'center', gap: '8px', whiteSpace: 'nowrap' }}
                  >
                    <FileJson size={14} /> Export as JSON
                  </button>
                  <button 
                    onClick={handleDownloadPDF} 
                    style={{ width: '100%', padding: '0.6rem 1rem', textAlign: 'left', background: 'none', border: 'none', color: 'var(--text-primary)', cursor: 'pointer', fontSize: '0.85rem', display: 'flex', alignItems: 'center', gap: '8px', whiteSpace: 'nowrap' }}
                  >
                    <FileText size={14} /> Export as PDF
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
        <div className={`score-badge ${final_score >= 80 ? 'high' : final_score >= 50 ? 'medium' : 'low'}`}>
          <AnimatedScore targetScore={final_score} /> / 100
        </div>
      </div>

      {verdict && (
        <div className="verdict-banner" style={{ 
          marginTop: '1.5rem', 
          marginBottom: '2rem',
          padding: '1.5rem', 
          borderRadius: '12px', 
          background: verdict === 'Pass' ? 'rgba(34, 197, 94, 0.1)' : verdict === 'Needs Improvement' ? 'rgba(234, 179, 8, 0.1)' : 'rgba(239, 68, 68, 0.1)',
          border: `1px solid ${verdict === 'Pass' ? 'rgba(34, 197, 94, 0.3)' : verdict === 'Needs Improvement' ? 'rgba(234, 179, 8, 0.3)' : 'rgba(239, 68, 68, 0.3)'}`
        }}>
          <h3 style={{ 
            color: verdict === 'Pass' ? '#4ade80' : verdict === 'Needs Improvement' ? '#facc15' : '#f87171', 
            fontSize: '1.5rem', 
            marginBottom: '0.8rem',
            textTransform: 'uppercase',
            fontWeight: '800',
            letterSpacing: '0.05em'
          }}>
            VERDICT: {verdict}
          </h3>
          <p style={{ color: 'var(--text-primary)', fontSize: '1.05rem', lineHeight: '1.6', marginBottom: major_issues && major_issues.length > 0 ? '1.2rem' : '0' }}>
            {consolidated_reasoning}
          </p>
          
          {major_issues && major_issues.length > 0 && (
            <div style={{ padding: '1rem', background: 'rgba(0,0,0,0.2)', borderRadius: '8px', border: '1px solid rgba(255,255,255,0.05)' }}>
              <h4 style={{ fontSize: '0.9rem', color: 'var(--text-secondary)', marginBottom: '0.5rem', textTransform: 'uppercase', letterSpacing: '0.05em', fontWeight: '600' }}>Key Findings</h4>
              <ul style={{ margin: 0, paddingLeft: '1.2rem', color: 'var(--text-primary)', fontSize: '0.95rem', lineHeight: '1.5' }}>
                {major_issues.map((issue, idx) => (
                  <li key={idx} style={{ marginBottom: '0.4rem' }}>{issue}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      <div className="breakdown-grid">
        <div className="breakdown-card">
          <div className="card-header">
            <h3>
              Relevance 
              <ConfidenceBadge score={breakdown.relevance.score} reasoning={breakdown.relevance.reasoning} />
            </h3>
            <span className="score">{breakdown.relevance.score}/5</span>
          </div>
          <div className="markdown-body">
            <ReactMarkdown>{breakdown.relevance.reasoning}</ReactMarkdown>
          </div>
        </div>

        <div className="breakdown-card">
          <div className="card-header">
            <h3>
              Accuracy
              <ConfidenceBadge score={breakdown.accuracy.score} reasoning={breakdown.accuracy.reasoning} />
            </h3>
            <span className="score">{breakdown.accuracy.score}/5</span>
          </div>
          <div className="markdown-body">
            <ReactMarkdown>{breakdown.accuracy.reasoning}</ReactMarkdown>
          </div>
        </div>

        <div className="breakdown-card">
          <div className="card-header">
            <h3>
              Completeness
              <ConfidenceBadge score={breakdown.completeness.score} reasoning={breakdown.completeness.reasoning} />
            </h3>
            <span className="score">{breakdown.completeness.score}/5</span>
          </div>
          <div className="markdown-body">
            <ReactMarkdown>{breakdown.completeness.reasoning}</ReactMarkdown>
          </div>
        </div>

        <div className="breakdown-card hallucination">
          <div className="card-header">
            <h3>
              Hallucination Penalty
              <ConfidenceBadge score={breakdown.hallucination.score} reasoning={breakdown.hallucination.reasoning} />
            </h3>
            <span className="score">{breakdown.hallucination.score}/5</span>
          </div>
          <div className="markdown-body">
            <ReactMarkdown>{breakdown.hallucination.reasoning}</ReactMarkdown>
          </div>
        </div>
      </div>
      
      {/* Interactive Sentence Hallucination Heatmap */}
      <SentenceHeatmap 
        aiResponse={data.ai_response}
        sourceDocument={data.source_document}
        referenceAnswer={data.reference_answer}
        hallucinationScore={breakdown?.hallucination?.score ?? 5}
        flaggedClaims={breakdown?.hallucination?.flagged_claims || []}
      />
      
      {/* Visual Diff Tool */}
      {data.reference_answer && (
        <div style={{ marginTop: '2rem' }}>
          <button 
            onClick={() => setShowDiff(!showDiff)}
            className="rag-toggle-btn"
            style={{
              background: 'transparent', border: '1px solid var(--input-border)', color: 'var(--text-primary)',
              padding: '0.8rem 1.5rem', borderRadius: '8px', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '0.5rem', fontWeight: '500', width: '100%'
            }}
          >
            {showDiff ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
            Visual Diff: Reference vs AI Response
          </button>
          
          {showDiff && renderDiff()}
        </div>
      )}

      {/* RAG Context */}
      {rag_context && (
        <div className="rag-context-section" style={{ marginTop: '1rem' }}>
          <button 
            className="rag-toggle-btn"
            onClick={() => setShowRag(!showRag)}
            style={{
              background: 'transparent', border: '1px solid var(--input-border)', color: 'var(--text-primary)',
              padding: '0.8rem 1.5rem', borderRadius: '8px', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '0.5rem', fontWeight: '500', width: '100%'
            }}
          >
            {showRag ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
            View Knowledge Base Sources Used
          </button>
          
          {showRag && (
            <div 
              className="rag-context-content"
              style={{ marginTop: '1rem', padding: '1.5rem', background: 'var(--input-bg)', border: '1px solid var(--input-border)', borderRadius: '8px', fontSize: '0.9rem', color: 'var(--text-secondary)', whiteSpace: 'pre-wrap', lineHeight: '1.6' }}
            >
              {rag_context}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default Results;
