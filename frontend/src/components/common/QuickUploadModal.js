import React, { useState } from 'react';
import { Upload, X } from 'lucide-react';
import { useQueryClient } from 'react-query';
import { documentsApi } from '../../services/api';
import { useWorkspace } from '../../context/WorkspaceContext';
import { useToast } from '../../context/ToastContext';

const QuickUploadModal = ({ open, onClose }) => {
  const { activeWorkspace, collections, refreshWorkspaces, refreshCollections } = useWorkspace();
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const [files, setFiles] = useState([]);
  const [collectionId, setCollectionId] = useState('');
  const [category, setCategory] = useState('');
  const [description, setDescription] = useState('');
  const [uploading, setUploading] = useState(false);

  if (!open) return null;

  const handleFiles = (fileList) => {
    setFiles(Array.from(fileList || []));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!files.length) return;
    const formData = new FormData();
    files.forEach((f) => formData.append('files', f));
    if (activeWorkspace?.id) formData.append('workspace_id', activeWorkspace.id);
    if (collectionId) formData.append('collection_id', collectionId);
    if (category) formData.append('category', category);
    if (description) formData.append('description', description);

    setUploading(true);
    try {
      const res = await documentsApi.upload(formData);
      const count = res.data.count || 1;
      showToast(`Uploaded ${count} document(s) successfully.`, 'success');
      queryClient.invalidateQueries('documents');
      queryClient.invalidateQueries('dashboard');
      refreshWorkspaces();
      refreshCollections();
      setFiles([]);
      setDescription('');
      onClose();
    } catch (err) {
      const detail = err.response?.data?.file?.[0] || err.response?.data?.error || 'Upload failed';
      showToast(String(detail), 'error');
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <strong>Upload Documents to {activeWorkspace?.name}</strong>
          <button className="icon-btn" onClick={onClose}>
            <X size={16} />
          </button>
        </div>
        <form onSubmit={handleSubmit}>
          <div className="modal-body">
            <div
              className="dropzone"
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                handleFiles(e.dataTransfer.files);
              }}
            >
              <input
                type="file"
                id="quick-upload-input"
                multiple
                accept=".pdf,.docx,.pptx,.txt,.md,.jpg,.jpeg,.png"
                style={{ display: 'none' }}
                onChange={(e) => handleFiles(e.target.files)}
              />
              <label htmlFor="quick-upload-input" style={{ cursor: 'pointer', display: 'block' }}>
                <Upload size={28} color="var(--primary)" style={{ marginBottom: '0.4rem' }} />
                <div><strong>Click or Drag & Drop multiple files</strong></div>
                <small className="text-muted">PDF, DOCX, PPTX, TXT, MD, JPG, PNG</small>
              </label>
            </div>

            {files.length > 0 && (
              <div style={{ marginTop: '0.85rem' }}>
                <div className="form-label">Selected ({files.length}):</div>
                <ul style={{ paddingInlineStart: '1.2rem', fontSize: '0.84rem' }}>
                  {files.map((f, i) => (
                    <li key={i}>
                      {f.name} ({(f.size / 1024).toFixed(1)} KB)
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="grid-2" style={{ marginTop: '0.9rem' }}>
              <div className="form-group">
                <label className="form-label">Collection</label>
                <select
                  className="select"
                  value={collectionId}
                  onChange={(e) => setCollectionId(e.target.value)}
                >
                  <option value="">No specific collection</option>
                  {collections.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Category</label>
                <input
                  className="input"
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  placeholder="e.g., Research, Policy, Specs"
                />
              </div>
            </div>

            <div className="form-group">
              <label className="form-label">Description (optional)</label>
              <textarea
                className="textarea"
                rows={2}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Brief context for these files..."
              />
            </div>
          </div>

          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={onClose}>
              Cancel
            </button>
            <button
              type="submit"
              className="btn btn-primary"
              disabled={uploading || files.length === 0}
            >
              {uploading ? 'Uploading...' : `Upload ${files.length || ''} File(s)`}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

export default QuickUploadModal;
