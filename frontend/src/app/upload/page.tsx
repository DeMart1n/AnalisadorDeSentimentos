'use client';

import { useState, useRef } from 'react';
import { AppLayout } from '@/components/AppLayout';
import { useAuth } from '@/lib/auth';
import { api, UploadResponse, AnalisarResponse, StatusAnaliseResponse, FonteImportada, ConversaListResponse } from '@/lib/api';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import axios from 'axios';
import { useRouter } from 'next/navigation';

const COR_SENTIMENTO = { positivo: 'text-[#10b981]', negativo: 'text-[#ef4444]', neutro: 'text-[#64748b]' };

export default function UploadPage() {
  const { user } = useAuth();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const router = useRouter();
  const queryClient = useQueryClient();
  
  const [file, setFile] = useState<File | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadSuccess, setUploadSuccess] = useState<UploadResponse | null>(null);
  
  const [selectedModel, setSelectedModel] = useState<'bertimbau' | 'lexico'>('bertimbau');
  const [analysisSuccess, setAnalysisSuccess] = useState<AnalisarResponse | null>(null);

  // a classificação roda nos workers: o POST só enfileira, o progresso vem do status
  const statusQuery = useQuery({
    queryKey: ['status-analise', analysisSuccess?.tarefa_id],
    queryFn: async () =>
      (await api.get<StatusAnaliseResponse>(`/conversas/analisar/${analysisSuccess!.tarefa_id}`)).data,
    enabled: !!analysisSuccess,
    // GET falhou (tarefa expirada, rede, Redis fora): para de consultar em vez de girar para sempre
    refetchInterval: (query) =>
      query.state.status !== 'error' && (query.state.data?.estado === 'processando' || !query.state.data) ? 2000 : false,
    retry: false,
  });
  const status = statusQuery.data;

  // histórico real: uma linha por fonte importada; recarrega quando a classificação termina
  const fontesQuery = useQuery({
    queryKey: ['fontes', status?.estado],
    queryFn: async () => (await api.get<{ fontes: FonteImportada[] }>('/fontes')).data.fontes,
  });
  const historico = (fontesQuery.data ?? []).slice(0, 5);

  // resultado do arquivo recém-importado, mostrado aqui mesmo quando a classificação termina
  const fonteImportada = uploadSuccess?.fonte;
  const concluiu = status?.estado === 'concluido';
  const resultadoQuery = useQuery({
    queryKey: ['conversas', 'fonte', fonteImportada, status?.estado],
    queryFn: async () =>
      (await api.get<ConversaListResponse>('/conversas', { params: { fonte: fonteImportada, limite: 500 } })).data,
    enabled: !!fonteImportada && concluiu,
  });

  const uploadMutation = useMutation({
    mutationFn: async (selectedFile: File) => {
      const formData = new FormData();
      formData.append('arquivo', selectedFile);
      const res = await api.post<UploadResponse>('/upload', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      return res.data;
    },
    onSuccess: (data) => {
      setUploadSuccess(data);
      setUploadError(null);
      queryClient.invalidateQueries({ queryKey: ['metricas'] });
      queryClient.invalidateQueries({ queryKey: ['conversas'] });
      queryClient.invalidateQueries({ queryKey: ['fontes'] });
    },
    onError: (error: unknown) => {
      setUploadSuccess(null);
      if (axios.isAxiosError(error) && error.response?.data) {
        setUploadError(error.response.data.erro || 'Erro ao processar arquivo.');
      } else {
        setUploadError('Falha ao processar o arquivo. Verifique se o formato está correto.');
      }
    }
  });

  const analisarMutation = useMutation({
    mutationFn: async ({ fonte, modelo }: { fonte: string; modelo: 'bertimbau' | 'lexico' }) => {
      const res = await api.post<AnalisarResponse>('/conversas/analisar', { 
        fonte,
        modelo,
        apenas_nao_classificadas: false
      });
      return res.data;
    },
    onSuccess: (data) => {
      setAnalysisSuccess(data);
      setUploadError(null);
      queryClient.invalidateQueries({ queryKey: ['metricas'] });
      queryClient.invalidateQueries({ queryKey: ['conversas'] });
      queryClient.invalidateQueries({ queryKey: ['fontes'] });
    },
    onError: (error: unknown) => {
      if (axios.isAxiosError(error) && error.response?.data) {
        setUploadError(error.response.data.erro || 'Erro ao disparar a classificação via IA.');
      } else {
        setUploadError('Erro ao disparar a classificação via IA. Tente novamente.');
      }
    }
  });
  const analisando = analisarMutation.isPending ||
    (!!analysisSuccess && !statusQuery.isError && status?.estado !== 'concluido' && status?.estado !== 'erro');

  if (user?.role !== 'ADMIN') {
    return (
      <AppLayout title="Acesso Negado">
        <div className="bg-error-container text-on-error-container p-6 rounded-xl border border-red-200">
          <p>Você não possui permissão (ADMIN) para enviar novas conversas para o sistema.</p>
        </div>
      </AppLayout>
    );
  }

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      setFile(e.target.files[0]);
      setUploadSuccess(null);
      setAnalysisSuccess(null);
      setUploadError(null);
    }
  };

  const handleProcess = () => {
    if (file) uploadMutation.mutate(file);
  };

  const handleAnalyze = () => {
    if (uploadSuccess?.fonte) {
      analisarMutation.mutate({ fonte: uploadSuccess.fonte, modelo: selectedModel });
    }
  };


  return (
    <AppLayout 
      title="Inserir Conversas" 
      subtitle="Faça o upload de lotes brutos e processe-os no motor de IA para extração de insights emocionais."
    >
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-space-xl items-start">
        {/* Coluna Principal: Upload */}
        <div className="xl:col-span-2 flex flex-col gap-space-lg">
          
          {/* Caixa de Upload */}
          {!uploadSuccess && (
            <div className="bg-surface-container-lowest rounded-xl border border-outline-variant p-space-lg flex flex-col shadow-sm">
              <div className="flex items-center justify-between mb-space-md">
                <h2 className="font-headline-sm text-headline-sm font-semibold text-on-surface">Nova Importação</h2>
              </div>
              
              {!file ? (
                <div 
                  className="border-2 border-dashed border-outline-variant rounded-xl bg-surface p-space-xl flex flex-col items-center justify-center text-center hover:border-primary hover:bg-surface-container-low transition-all duration-200 cursor-pointer min-h-[280px]"
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => {
                    e.preventDefault();
                    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
                      setFile(e.dataTransfer.files[0]);
                    }
                  }}
                  onClick={() => fileInputRef.current?.click()}
                >
                  <input type="file" accept=".json,.csv" className="hidden" ref={fileInputRef} onChange={handleFileChange} />
                  <div className="w-16 h-16 rounded-full bg-surface-container-high flex items-center justify-center text-primary mb-4 shadow-sm">
                    <span className="material-symbols-outlined text-3xl">upload_file</span>
                  </div>
                  <h3 className="font-headline-sm text-lg font-semibold text-on-surface mb-1">
                    Arraste seu arquivo aqui ou clique para selecionar
                  </h3>
                  <p className="text-sm text-outline max-w-sm mb-6">
                    São suportados arquivos estruturados em .JSON ou .CSV (codificação UTF-8)
                  </p>
                  <button className="px-6 py-2 rounded-lg bg-primary text-white font-label-md text-sm font-semibold hover:bg-primary/90 transition-all shadow-sm">
                    Procurar no Computador
                  </button>
                </div>
              ) : (
                <div className="border border-outline-variant rounded-xl bg-surface-container-lowest p-6 flex flex-col">
                  <div className="flex items-start justify-between mb-6">
                    <div className="flex items-center gap-4">
                      <div className="w-12 h-12 rounded-lg bg-[#eef2ff] text-[#4f46e5] flex items-center justify-center">
                        <span className="material-symbols-outlined text-2xl">description</span>
                      </div>
                      <div>
                        <div className="font-semibold text-on-surface text-lg">{file.name}</div>
                        <div className="text-sm text-outline">{(file.size / 1024 / 1024).toFixed(2)} MB</div>
                      </div>
                    </div>
                    <button className="w-8 h-8 rounded-full flex items-center justify-center text-outline hover:bg-surface-container hover:text-error transition-colors" onClick={() => setFile(null)}>
                      <span className="material-symbols-outlined text-xl">close</span>
                    </button>
                  </div>
                  
                  <button 
                    onClick={handleProcess}
                    disabled={uploadMutation.isPending}
                    className="w-full py-3 rounded-lg bg-primary hover:bg-primary/90 text-white font-label-md font-semibold transition-all shadow-sm flex items-center justify-center gap-2 disabled:opacity-50"
                  >
                    {uploadMutation.isPending ? <span className="material-symbols-outlined animate-spin">sync</span> : <span className="material-symbols-outlined">upload</span>}
                    {uploadMutation.isPending ? 'Importando Lote...' : 'Iniciar Importação Segura'}
                  </button>
                </div>
              )}

              {uploadError && (
                <div className="mt-4 p-4 bg-[#fff1f2] border border-[#fecdd3] text-[#9f1239] rounded-lg text-sm font-medium flex items-start gap-2">
                  <span className="material-symbols-outlined text-[18px]">error</span>
                  {uploadError}
                </div>
              )}
            </div>
          )}

          {/* Estado de Sucesso / Lote Pronto para Análise */}
          {uploadSuccess && (
            <div className="bg-surface-container-lowest rounded-xl border border-outline-variant p-space-lg flex flex-col shadow-sm">
              <div className="flex items-center gap-3 mb-6">
                <div className="w-10 h-10 rounded-full bg-[#ecfdf5] text-[#10b981] flex items-center justify-center">
                  <span className="material-symbols-outlined">task_alt</span>
                </div>
                <div>
                  <h2 className="font-headline-sm text-headline-sm font-semibold text-on-surface">Lote Pronto para Análise</h2>
                  <p className="text-sm text-outline">O arquivo foi verificado e salvo com sucesso no banco de dados.</p>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-4 mb-6">
                <div className="p-4 border border-outline-variant rounded-lg bg-surface-container-low text-center">
                  <div className="text-2xl font-bold text-on-surface">{uploadSuccess.conversas}</div>
                  <div className="text-xs uppercase tracking-wider text-outline font-semibold">Conversas Únicas</div>
                </div>
                <div className="p-4 border border-outline-variant rounded-lg bg-surface-container-low text-center">
                  <div className="text-2xl font-bold text-on-surface">{uploadSuccess.mensagens}</div>
                  <div className="text-xs uppercase tracking-wider text-outline font-semibold">Mensagens Lidas</div>
                </div>
              </div>

              {status?.estado !== 'concluido' ? (
                <div className="flex flex-col border-t border-outline-variant pt-6">
                  <h3 className="font-semibold text-on-surface mb-2">Classificação por Inteligência Artificial</h3>
                  <p className="text-sm text-on-surface-variant mb-4">
                    Escolha o motor de classificação desejado para processar os sentimentos das mensagens deste lote:
                  </p>

                  {/* Seletor de Modelo */}
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mb-6">
                    <label 
                      onClick={() => setSelectedModel('lexico')}
                      className={`cursor-pointer p-4 rounded-xl border transition-all flex flex-col gap-1 ${
                        selectedModel === 'lexico' 
                          ? 'border-[#4f46e5] bg-[#eef2ff]' 
                          : 'border-outline-variant bg-surface hover:bg-surface-container-low'
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-sm text-on-surface">Léxico (Instantâneo)</span>
                        <input type="radio" name="model" checked={selectedModel === 'lexico'} onChange={() => setSelectedModel('lexico')} className="accent-[#4f46e5]" />
                      </div>
                      <span className="text-xs text-outline">Piso comparativo baseado em dicionário. Só sentimento, sem emoções.</span>
                    </label>

                    <label 
                      onClick={() => setSelectedModel('bertimbau')}
                      className={`cursor-pointer p-4 rounded-xl border transition-all flex flex-col gap-1 ${
                        selectedModel === 'bertimbau' 
                          ? 'border-[#4f46e5] bg-[#eef2ff]' 
                          : 'border-outline-variant bg-surface hover:bg-surface-container-low'
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-sm text-on-surface">BERTimbau (Deep Learning)</span>
                        <input type="radio" name="model" checked={selectedModel === 'bertimbau'} onChange={() => setSelectedModel('bertimbau')} className="accent-[#4f46e5]" />
                      </div>
                      <span className="text-xs text-outline">Modelo Transformer: sentimento e emoções. Roda em fila, com progresso abaixo.</span>
                    </label>
                  </div>

                  <button 
                    onClick={handleAnalyze}
                    disabled={analisando}
                    className="w-full py-3 rounded-lg bg-[#4f46e5] text-white font-label-md font-semibold hover:bg-[#4338ca] transition-all shadow-sm flex items-center justify-center gap-2 disabled:opacity-70"
                  >
                    {analisando ? <span className="material-symbols-outlined animate-spin text-xl">sync</span> : <span className="material-symbols-outlined text-xl">psychology</span>}
                    {analisando
                      ? `Classificando via ${selectedModel === 'bertimbau' ? 'BERTimbau' : 'Léxico'}...`
                      : `Executar Análise com ${selectedModel === 'bertimbau' ? 'BERTimbau' : 'Léxico'}`}
                  </button>
                  {analisando && (
                    <p className="text-center text-xs text-outline mt-3">
                      {status
                        ? `${status.lotes_concluidos} de ${status.lotes} lotes · ${status.mensagens_classificadas} mensagens classificadas`
                        : 'Enviando para a fila de classificação...'}
                    </p>
                  )}
                  {status?.estado === 'erro' && (
                    <p className="text-center text-xs text-red-700 mt-3">
                      A classificação falhou: {status.erro}. Tente novamente.
                    </p>
                  )}
                  {statusQuery.isError && (
                    <p className="text-center text-xs text-red-700 mt-3">
                      Não foi possível consultar o progresso da classificação. Tente novamente.
                    </p>
                  )}

                  {uploadError && (
                    <div className="mt-4 p-4 bg-[#fff1f2] border border-[#fecdd3] text-[#9f1239] rounded-lg text-sm font-medium flex items-start gap-2">
                      <span className="material-symbols-outlined text-[18px]">error</span>
                      <div>
                        <strong className="block font-semibold">Falha na classificação:</strong>
                        <span>{uploadError}</span>
                      </div>
                    </div>
                  )}
                </div>
              ) : (
                <div className="flex flex-col border-t border-outline-variant pt-6">
                  <div className="p-4 bg-[#ecfdf5] border border-[#a7f3d0] rounded-lg flex flex-col items-center justify-center text-center">
                    <span className="material-symbols-outlined text-3xl text-[#10b981] mb-2">auto_awesome</span>
                    <h3 className="font-semibold text-[#065f46] text-lg">Classificação Finalizada!</h3>
                    <p className="text-sm text-[#047857] mt-1 mb-4">
                      Todas as {status.mensagens_classificadas} mensagens foram classificadas com sucesso.
                    </p>
                    <div className="flex items-center gap-3 w-full">
                      <button 
                        onClick={() => router.push('/conversas')}
                        className="flex-1 py-2 rounded bg-white border border-[#a7f3d0] text-[#065f46] font-semibold text-sm hover:bg-gray-50 transition-colors"
                      >
                        Ver Conversas
                      </button>
                      <button 
                        onClick={() => router.push('/')}
                        className="flex-1 py-2 rounded bg-[#10b981] text-white font-semibold text-sm hover:bg-[#059669] transition-colors"
                      >
                        Ir para Dashboard
                      </button>
                    </div>
                  </div>

                  {/* Resultado por conversa do arquivo importado */}
                  <div className="mt-4 rounded-lg border border-outline-variant overflow-hidden">
                    <div className="px-4 py-2.5 bg-surface-container-low text-xs font-bold uppercase tracking-wider text-on-surface-variant">
                      Resultado das {resultadoQuery.data?.total ?? '…'} conversas importadas
                    </div>
                    {resultadoQuery.isError && (
                      <p className="px-4 py-3 text-sm text-red-700">Não foi possível carregar o resultado.</p>
                    )}
                    <div className="max-h-80 overflow-y-auto divide-y divide-surface-container">
                      {resultadoQuery.data?.conversas.map((c) => (
                        <button
                          key={c.id}
                          onClick={() => router.push(`/conversas/${c.id}`)}
                          className="w-full flex items-center justify-between gap-3 px-4 py-2.5 text-left hover:bg-surface-container-low transition-colors"
                        >
                          <span className="font-mono text-sm font-semibold text-on-surface truncate">#{c.origem_id}</span>
                          {c.indicadores ? (
                            <span className="flex items-center gap-1.5 text-xs font-semibold capitalize shrink-0">
                              <span className={COR_SENTIMENTO[c.indicadores.abertura]}>{c.indicadores.abertura}</span>
                              <span className="material-symbols-outlined text-[14px] text-outline">arrow_forward</span>
                              <span className={COR_SENTIMENTO[c.indicadores.encerramento]}>{c.indicadores.encerramento}</span>
                            </span>
                          ) : (
                            <span className="text-xs text-outline shrink-0">sem mensagens de cliente</span>
                          )}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Coluna Secundária: Histórico de importações (GET /api/fontes) */}
        <div className="xl:col-span-1 bg-surface-container-lowest rounded-xl border border-outline-variant p-space-lg shadow-sm">
          <div className="flex items-center gap-2 mb-space-md pb-space-sm border-b border-outline-variant">
            <span className="material-symbols-outlined text-outline">history</span>
            <h2 className="font-headline-sm text-lg font-semibold text-on-surface">Histórico Recente</h2>
          </div>

          <div className="flex flex-col gap-4">
            {fontesQuery.isError && <p className="text-sm text-outline">Não foi possível carregar o histórico.</p>}
            {fontesQuery.isSuccess && historico.length === 0 && (
              <p className="text-sm text-outline">Nenhum arquivo importado ainda.</p>
            )}
            {historico.map((item) => {
              const concluido = item.mensagens_cliente > 0 && item.classificadas === item.mensagens_cliente;
              return (
                <div key={item.fonte} className="flex flex-col gap-2 p-3 rounded-lg border border-surface-container-high bg-surface">
                  <div className="flex justify-between items-start gap-2">
                    <span className="font-medium text-sm text-on-surface truncate" title={item.fonte}>{item.fonte}</span>
                    <span className={`shrink-0 text-[10px] uppercase font-bold px-2 py-0.5 rounded-full ${concluido ? 'bg-[#ecfdf5] text-[#10b981]' : 'bg-[#fffbeb] text-[#b45309]'}`}>
                      {concluido ? 'concluído' : 'pendente'}
                    </span>
                  </div>
                  <div className="text-xs text-outline">
                    {item.conversas} conversas • {item.classificadas} de {item.mensagens_cliente} mensagens classificadas
                  </div>
                  <div className="flex justify-between items-center mt-1">
                    <span className="text-xs text-outline">
                      {new Date(item.importada_em).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })}
                    </span>
                    <span className="text-xs font-semibold text-on-surface-variant flex items-center gap-1">
                      <span className="material-symbols-outlined text-[14px]">chat</span> {item.total_mensagens}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>

          <button
            onClick={() => router.push('/conversas')}
            className="w-full mt-4 py-2 text-xs font-bold text-primary hover:bg-primary/10 rounded transition-colors uppercase tracking-wider"
          >
            Ver Conversas
          </button>
        </div>
      </div>
    </AppLayout>
  );
}
