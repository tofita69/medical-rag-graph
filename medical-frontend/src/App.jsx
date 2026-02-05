import { useState, useEffect, useRef, useCallback } from 'react';
import ForceGraph2D from 'react-force-graph-2d';
import axios from 'axios';
import { Send, Activity, MessageSquare, FileText, X, BarChart2, Eye, GripVertical } from 'lucide-react';
import { BarChart, Bar, XAxis, YAxis, Tooltip as RechartsTooltip, ResponsiveContainer, Cell } from 'recharts';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import './App.css';

function App() {
  const [patients, setPatients] = useState([]);
  const [selectedPatient, setSelectedPatient] = useState('');
  const [graphData, setGraphData] = useState({ nodes: [], links: [] });
  const [chatHistory, setChatHistory] = useState([
    { role: 'assistant', content: 'Bonjour ! Je suis votre assistant médical.' }
  ]);
  const [userInput, setUserInput] = useState('');
  const [loading, setLoading] = useState(false);
  
  // États UI
  const [stats, setStats] = useState({ conditions: [], drugs: [] });
  const [showStats, setShowStats] = useState(false);
  const [selectedNodeInfo, setSelectedNodeInfo] = useState(null);
  const [pdfFile, setPdfFile] = useState(null); 
  
  // --- GESTION DU REDIMENSIONNEMENT ---
  const [pdfWidth, setPdfWidth] = useState(600); // Largeur de départ du PDF
  const isResizing = useRef(false);
  const graphContainerRef = useRef(null);
  const [graphDimensions, setGraphDimensions] = useState({ width: 0, height: 0 });
  const graphRef = useRef();
  const chatEndRef = useRef(null); // Pour l'auto-scroll du chat

  // Légende
  const legendItems = [
    { label: 'Patient', color: '#3b82f6' },
    { label: 'Pathologie', color: '#ef4444' },
    { label: 'Médicament', color: '#10b981' },
    { label: 'Signe Vital', color: '#f59e0b' },
    { label: 'Imagerie', color: '#ec4899' },
    { label: 'Famille', color: '#a855f7' },
  ];

  // 1. Initialisation Données
  useEffect(() => { fetchGlobalData(); }, []);

  const fetchGlobalData = async () => {
    try {
      const patRes = await axios.get('http://localhost:5000/api/patients');
      setPatients(patRes.data);
      if (patRes.data.length > 0 && !selectedPatient) setSelectedPatient(patRes.data[0]);
      const statRes = await axios.get('http://localhost:5000/api/stats');
      setStats(statRes.data);
    } catch (err) { console.error(err); }
  };

  // 2. Chargement Graphe
  useEffect(() => {
    if (!selectedPatient) return;
    axios.get(`http://localhost:5000/api/graph/${selectedPatient}`)
      .then(res => { setGraphData(res.data); setSelectedNodeInfo(null); })
      .catch(err => console.error(err));
  }, [selectedPatient]);

  // 3. OBSERVER LA TAILLE DU CONTENEUR GRAPHE
  useEffect(() => {
    if (!graphContainerRef.current) return;
    
    const resizeObserver = new ResizeObserver((entries) => {
      for (let entry of entries) {
        setGraphDimensions({
          width: entry.contentRect.width,
          height: entry.contentRect.height
        });
      }
    });

    resizeObserver.observe(graphContainerRef.current);
    return () => resizeObserver.disconnect();
  }, [pdfFile, pdfWidth]); // Recalcule si le PDF change de taille

  // 4. LOGIQUE DE LA SOURIS (DRAG AND DROP)
  const startResizing = useCallback(() => { isResizing.current = true; }, []);
  const stopResizing = useCallback(() => { isResizing.current = false; }, []);
  
  const resize = useCallback((e) => {
    if (isResizing.current) {
      // Calcul : Largeur Totale - Position Souris - Largeur Chat (350px)
      const newWidth = window.innerWidth - e.clientX - 350;
      // Limites min et max pour ne pas casser l'interface
      if (newWidth > 300 && newWidth < window.innerWidth - 400) {
        setPdfWidth(newWidth);
      }
    }
  }, []);

  useEffect(() => {
    window.addEventListener("mousemove", resize);
    window.addEventListener("mouseup", stopResizing);
    return () => {
      window.removeEventListener("mousemove", resize);
      window.removeEventListener("mouseup", stopResizing);
    };
  }, [resize, stopResizing]);

  // Auto-scroll chat
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chatHistory]);

  // Chatbot Logic
  const handleSendMessage = async () => {
    if (!userInput.trim()) return;
    const newMsg = { role: 'user', content: userInput };
    setChatHistory(prev => [...prev, newMsg]);
    setUserInput('');
    setLoading(true);
    try {
      const res = await axios.post('http://localhost:5000/api/chat', { message: userInput });
      let aiResponse = res.data.response;
      if (aiResponse.includes("Empty Response")) aiResponse = "Pas d'info pertinente.";
      setChatHistory(prev => [...prev, { role: 'assistant', content: aiResponse }]);
    } catch (err) { setChatHistory(prev => [...prev, { role: 'assistant', content: "Erreur IA." }]); }
    setLoading(false);
  };

  // Rendu Canvas
  const paintNode = (node, ctx, globalScale) => {
    const label = node.name; const fontSize = 12 / globalScale;
    let color = '#64748b';
    if (node.group === 'Patient') color = '#3b82f6';
    if (node.group === 'Condition') color = '#ef4444';
    if (node.group === 'Drug') color = '#10b981';
    if (node.group === 'VitalSign') color = '#f59e0b';
    if (node.group === 'MedicalImage') color = '#ec4899';
    if (node.group === 'Family') color = '#a855f7';
    const radius = node.val ? node.val / 2 : 5;
    ctx.beginPath(); ctx.arc(node.x, node.y, radius, 0, 2 * Math.PI, false); ctx.fillStyle = color; ctx.fill();
    if (selectedNodeInfo && selectedNodeInfo.id === node.id) { ctx.lineWidth = 2 / globalScale; ctx.strokeStyle = '#fff'; ctx.stroke(); }
    ctx.font = `${fontSize}px Sans-Serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'top'; ctx.fillStyle = 'rgba(255, 255, 255, 1)';
    const lines = label.split('\n'); lines.forEach((line, i) => ctx.fillText(line, node.x, node.y + radius + 2 + (i * fontSize)));
  };

  const paintLink = (link, ctx, globalScale) => {
    const start = link.source; const end = link.target;
    if (typeof start !== 'object' || typeof end !== 'object') return;
    const textX = start.x + (end.x - start.x) / 2; const textY = start.y + (end.y - start.y) / 2;
    const label = link.label; if (!label) return;
    const fontSize = 10 / globalScale; ctx.font = `${fontSize}px Sans-Serif`;
    const textWidth = ctx.measureText(label).width;
    ctx.fillStyle = 'rgba(15, 23, 42, 0.8)'; ctx.fillRect(textX - textWidth / 2 - 2, textY - fontSize / 2 - 2, textWidth + 4, fontSize + 4);
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillStyle = '#94a3b8'; ctx.fillText(label, textX, textY);
  };

  return (
    <div className="app-container">
      
      {/* 1. GRAPHE (Prend tout l'espace restant "flex: 1") */}
      <div className="graph-container" ref={graphContainerRef}>
        <div className="overlay-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}><Activity color="#55A6F2" /><h3>Medical Explorer</h3></div>
          <div style={{ display: 'flex', gap: '10px' }}>
            <button onClick={() => setShowStats(!showStats)} className="stats-btn" style={{ display: 'flex', alignItems: 'center', gap: '5px', background: '#334155', color: 'white', border: 'none', padding: '5px 10px', borderRadius: '5px', cursor: 'pointer' }}><BarChart2 size={16} /> Stats</button>
            <select value={selectedPatient} onChange={(e) => setSelectedPatient(e.target.value)}>{patients.map(p => <option key={p} value={p}>{p}</option>)}</select>
          </div>
        </div>

        <div className="legend-container">
          <h4>Légende</h4>
          <div className="legend-items">
            {legendItems.map((item, idx) => (
              <div key={idx} className="legend-item">
                <span className="dot" style={{ backgroundColor: item.color }}></span>
                <span>{item.label}</span>
              </div>
            ))}
          </div>
        </div>

        {showStats && (
          <div className="stats-overlay-full">
            <div className="stats-content">
              <div className="stats-header">
                <h2>📊 Statistiques</h2>
                <button onClick={() => setShowStats(false)}><X size={24}/></button>
              </div>
              <div className="charts-grid">
                <div className="chart-card">
                  <h4>Pathologies</h4>
                  <ResponsiveContainer width="100%" height={250}>
                    <BarChart data={stats.conditions} layout="vertical">
                      <XAxis type="number" hide />
                      <YAxis dataKey="name" type="category" width={100} tick={{fill: '#cbd5e1', fontSize: 12}} />
                      <RechartsTooltip contentStyle={{backgroundColor: '#1e293b'}} />
                      <Bar dataKey="count" fill="#ef4444" radius={[0, 4, 4, 0]}>
                        {stats.conditions.map((e, i) => <Cell key={i} fill={['#ef4444', '#f87171'][i%2]} />)}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <div className="chart-card">
                  <h4>Traitements</h4>
                  <ResponsiveContainer width="100%" height={250}>
                    <BarChart data={stats.drugs} layout="vertical">
                      <XAxis type="number" hide />
                      <YAxis dataKey="name" type="category" width={100} tick={{fill: '#cbd5e1', fontSize: 12}} />
                      <RechartsTooltip contentStyle={{backgroundColor: '#1e293b'}} />
                      <Bar dataKey="count" fill="#10b981" radius={[0, 4, 4, 0]}>
                        {stats.drugs.map((e, i) => <Cell key={i} fill={['#10b981', '#34d399'][i%2]} />)}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>
          </div>
        )}

       {selectedNodeInfo && (
          <div className="node-details-panel">
            <div className="panel-header">
              <h4><FileText size={16}/> Détails</h4>
              <button onClick={() => setSelectedNodeInfo(null)}><X size={16}/></button>
            </div>
            <div className="panel-content">
              <p><strong>Type :</strong> <span className={`badge ${selectedNodeInfo.group}`}>{selectedNodeInfo.group}</span></p>
              <p><strong>Nom :</strong> {selectedNodeInfo.name.replace('\n', ' ')}</p>
              
              {/* --- NEW CODE STARTS HERE --- */}
              {selectedNodeInfo.group === 'Patient' && (
                <div style={{marginTop: '10px', padding: '10px', background: '#334155', borderRadius: '5px'}}>
                   <p><strong>🎂 Age :</strong> {selectedNodeInfo.age || 'N/A'}</p>
                   <p><strong>⚧️ Sexe :</strong> {selectedNodeInfo.sex || 'N/A'}</p>
                </div>
              )}
              {/* --- NEW CODE ENDS HERE --- */}

              <p style={{fontSize: '0.8rem', marginTop: '10px', color: '#64748b'}}>ID: {selectedNodeInfo.id}</p>
            </div>
          </div>
        )}
        
        {/* On vérifie que la largeur est > 0 avant d'afficher pour éviter les bugs visuels */}
        {graphDimensions.width > 0 && (
          <ForceGraph2D 
            ref={graphRef} 
            width={graphDimensions.width} 
            height={graphDimensions.height} 
            graphData={graphData} 
            nodeCanvasObject={paintNode} 
            linkCanvasObject={paintLink} 
            linkCanvasObjectMode={() => 'after'} 
            onNodeClick={(node) => { setSelectedNodeInfo(node); graphRef.current.centerAt(node.x, node.y, 1000); graphRef.current.zoom(4, 1000); }} 
            linkColor={() => '#475569'} 
            backgroundColor="#0f172a" 
          />
        )}
      </div>

      {/* 2. POIGNÉE DE REDIMENSIONNEMENT */}
      {pdfFile && (
        <div className="resizer" onMouseDown={startResizing}>
          <GripVertical size={16} color="#64748b" />
        </div>
      )}

      {/* 3. PDF VIEWER */}
      {pdfFile && (
        <div className="pdf-column" style={{ width: pdfWidth, flex: 'none' }}>
          <div className="pdf-header">
            <span style={{display: 'flex', gap: '10px', alignItems: 'center'}}><Eye size={18}/> Aperçu</span>
            <button onClick={() => setPdfFile(null)}><X size={18}/></button>
          </div>
          <iframe src={pdfFile} width="100%" height="100%" title="PDF" style={{border: 'none', background: 'white', flex: 1}}></iframe>
        </div>
      )}

      {/* 4. CHAT */}
      <div className="sidebar">
        <div className="chat-header">
          <MessageSquare size={20} /><span>Assistant IA RAG</span>
        </div>
        
        <div className="chat-history">
          {chatHistory.map((msg, idx) => (
            <div key={idx} className={`message ${msg.role}`}>
              <strong>{msg.role === 'user' ? 'Vous' : 'Assistant IA'} :</strong>
              <div className="markdown-content">
                {msg.role === 'assistant' ? (
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>
                    {msg.content}
                  </ReactMarkdown>
                ) : (
                  msg.content
                )}
              </div>
            </div>
          ))}
          {loading && <div className="message assistant">Typing...</div>}
          <div ref={chatEndRef} />
        </div>

        <div className="input-area">
          <input type="text" placeholder="Question..." value={userInput} onChange={(e) => setUserInput(e.target.value)} onKeyPress={(e) => e.key === 'Enter' && handleSendMessage()} />
          <button onClick={handleSendMessage} disabled={loading}><Send size={18} /></button>
        </div>

        <div style={{ padding: '20px', borderTop: '1px solid #334155', backgroundColor: '#1e293b' }}>
          <h4 style={{ margin: '0 0 10px 0', fontSize: '0.9rem', color: '#94a3b8' }}>Ajouter un dossier (PDF)</h4>
          <input type="file" accept="application/pdf" onChange={async (e) => { 
            const file = e.target.files[0]; if (!file) return; 
            const fileUrl = URL.createObjectURL(file); setPdfFile(fileUrl); 
            const formData = new FormData(); formData.append('file', file); 
            setChatHistory(prev => [...prev, { role: 'assistant', content: "📥 Analyse..." }]); 
            try { 
              const res = await axios.post('http://localhost:5000/api/upload', formData, { headers: { 'Content-Type': 'multipart/form-data' }}); 
              setChatHistory(prev => [...prev, { role: 'assistant', content: `✅ ${res.data.message}` }]); 
              fetchGlobalData(); 
            } catch (err) { setChatHistory(prev => [...prev, { role: 'assistant', content: "❌ Erreur upload." }]); } 
          }} style={{ color: 'white', fontSize: '0.8rem', width: '100%' }} />
        </div>
      </div>

    </div>
  );
}
export default App;