# -*- coding: utf-8 -*-
"""
Dominó Amazonense - Servidor Web (Versão 30.0 - Múltiplas Salas)
Features:
- Arquitetura de Múltiplas Salas.
- Lobby principal para criar/entrar em salas.
- Salas com nome e senha (opcional).
- Limpeza automática de salas vazias.
- Todo o estado do jogo é encapsulado por sala.
- (Mantém todas as features da V29.2, como Bots, Undo/Redo, etc.)
"""
import random
import time
import math
import copy
from flask import Flask, render_template, request, session
from flask_socketio import SocketIO, emit, join_room, leave_room, send

# ---------------------------
# Configuração do Servidor
# ---------------------------
app = Flask(__name__)
app.config['SECRET_KEY'] = 'seu-segredo-super-secreto!' # Mude isso
socketio = SocketIO(app, ping_timeout=30, ping_interval=10)

# ---------------------------
# Estado Global do Servidor
# ---------------------------

# NÃO USAMOS MAIS VARIÁVEIS GLOBAIS DE JOGO.
# Em vez disso, gerenciamos um dicionário de salas ativas.
# A chave é um 'room_id' (usaremos o nome da sala por simplicidade)
# O valor é um objeto 'Room'
ACTIVE_ROOMS = {} 

# Mapeia o SID de um jogador para a sala em que ele está.
# { 'sid_123': 'Sala do Zé', 'sid_456': 'Sala do Zé' }
PLAYER_TO_ROOM_MAP = {}

# ---------------------------
# Definições das Classes
# ---------------------------

class Tabuleiro:
    # (O CÓDIGO DA CLASSE Tabuleiro É IDÊNTICO AO anterior.PY)
    # ... (copiado abaixo para ser completo) ...
    def __init__(self):
        self.centro = None
        self.pontas_jogadas = {'N': [], 'S': [], 'L': [], 'O': []}
        self.valores_pontas_abertas = {'N': None, 'S': None, 'L': None, 'O': None} 
        self.historico_jogadas = []
        self.estado = 'INICIAL' 
        self.orientacao_centro = None 

    def esta_vazio(self):
        return self.estado == 'INICIAL'

    def atualizar_valores_pontas(self):
        if self.estado == 'INICIAL': 
            self.valores_pontas_abertas = {'N': None, 'S': None, 'L': None, 'O': None}
            return
        
        val_centro = self.centro[0]
        v = {'N': None, 'S': None, 'L': None, 'O': None, 'CENTRO_SCORE': None} 
        
        def get_valor_jogado(ponta_nome):
            if not self.pontas_jogadas[ponta_nome]:
                return None 
            
            ultima_peca = self.pontas_jogadas[ponta_nome][-1]
            if eh_carroca(ultima_peca):
                return ultima_peca[0] + ultima_peca[1]
            else:
                return ultima_peca[1] 

        soma_centro = self.centro[0] + self.centro[1]
        
        if self.estado == 'CARROCA_NA_MESA':
            v['CENTRO_SCORE'] = soma_centro 
        
        elif self.estado == 'UMA_PONTA_JOGADA':
            v['CENTRO_SCORE'] = soma_centro
            if self.orientacao_centro == 'horizontal':
                v['N'] = get_valor_jogado('N')
                v['S'] = get_valor_jogado('S')
            else:
                v['L'] = get_valor_jogado('L')
                v['O'] = get_valor_jogado('O')
        
        elif self.estado == 'DUAS_PONTAS_JOGADAS':
            v['CENTRO_SCORE'] = None # Fechou
            if self.orientacao_centro == 'horizontal':
                v['N'] = get_valor_jogado('N')
                v['S'] = get_valor_jogado('S')
            else:
                v['L'] = get_valor_jogado('L')
                v['O'] = get_valor_jogado('O')
        
        elif self.estado == 'QUATRO_PONTAS_ABERTAS':
            v['CENTRO_SCORE'] = None 
            v['N'] = get_valor_jogado('N')
            v['S'] = get_valor_jogado('S')
            v['L'] = get_valor_jogado('L')
            v['O'] = get_valor_jogado('O')
            
        self.valores_pontas_abertas = v


    def obter_jogadas_possiveis(self, mao, rodada_num_atual):
        if self.estado == 'INICIAL':
            if rodada_num_atual == 1:
                if (6,6) in mao: 
                    return [((6,6), 'CENTRO', (6,6))]
                else: 
                    return []
            else: 
                carrocas_na_mao = [p for p in mao if eh_carroca(p)]
                if carrocas_na_mao:
                    return [(c, 'CENTRO', c) for c in carrocas_na_mao]
                else:
                    return []
        
        jogadas = []
        val_centro = self.centro[0]
        neces = {} 
        
        pontas_ativas = []
        if self.estado in ['CARROCA_NA_MESA', 'UMA_PONTA_JOGADA', 'DUAS_PONTAS_JOGADAS']:
            if self.orientacao_centro == 'horizontal':
                pontas_ativas = ['N', 'S']
            else: 
                pontas_ativas = ['L', 'O']
        else: 
            pontas_ativas = ['N', 'S', 'L', 'O']
            
        for ponta in pontas_ativas:
            neces[ponta] = self.pontas_jogadas[ponta][-1][1] if self.pontas_jogadas[ponta] else val_centro

        for peca in set(mao): 
            a,b = peca
            for ponta, val in neces.items():
                if val is None: continue 
                if a == val: jogadas.append((peca, ponta, (a,b)))
                elif b == val: jogadas.append((peca, ponta, (b,a)))
        
        return list(set(jogadas)) 

    def jogar(self, peca, ponta, peca_orientada=None, nome_jogador=None):
        if self.estado == 'INICIAL':
            if not eh_carroca(peca): return False, "Erro: A primeira jogada deve ser uma carroça."
            self.centro = peca
            
            if peca in [(1,1), (2,2), (3,3)]:
                 self.orientacao_centro = 'vertical' 
            else:
                 self.orientacao_centro = 'horizontal' 
            
            self.estado = 'CARROCA_NA_MESA' 
            self.historico_jogadas.append((nome_jogador, peca, 'CENTRO')) 
        else:
            if ponta not in self.pontas_jogadas: return False, "Ponta inválida."
            self.pontas_jogadas[ponta].append(peca_orientada)
            self.historico_jogadas.append((nome_jogador, peca, ponta))
            
            if self.estado == 'CARROCA_NA_MESA': 
                self.estado = 'UMA_PONTA_JOGADA' 
            elif self.estado == 'UMA_PONTA_JOGADA':
                if self.orientacao_centro == 'horizontal':
                    if self.pontas_jogadas['N'] and self.pontas_jogadas['S']:
                        self.estado = 'DUAS_PONTAS_JOGADAS'
                else: 
                    if self.pontas_jogadas['L'] and self.pontas_jogadas['O']:
                        self.estado = 'DUAS_PONTAS_JOGADAS'
        
        self.atualizar_valores_pontas() 
        return True, f"{peca_para_str(peca)} jogada."

    def calcular_pontos_atuais(self):
        if self.estado == 'INICIAL': 
            return 0
        
        soma = sum(v for v in self.valores_pontas_abertas.values() if v is not None)
        pontos = 0
        
        if soma > 0 and soma % 5 == 0:
            pontos = soma
            
        return pontos 

    def checar_transicao_fase(self):
        aviso_transicao = ""
        if self.estado == 'DUAS_PONTAS_JOGADAS':
            self.estado = 'QUATRO_PONTAS_ABERTAS'
            self.atualizar_valores_pontas() 
            aviso_transicao = "AVISO: Todas as 4 PONTAS estão abertas!"

        return aviso_transicao
    
    def reset(self):
        self.__init__()

class GameState:
    """Encapsula TODO o estado de UM jogo que antes era global."""
    def __init__(self):
        self.MAOS = {} 
        self.TABULEIRO_GLOBAL = Tabuleiro()
        self.PLACAR = {'A': 0, 'B': 0}
        self.JOGADOR_ATUAL_IDX = 0
        self.JOGADORES_NA_ORDEM = ['P1 (Time A)', 'P2 (Time B)', 'P3 (Time A)', 'P4 (Time B)']
        self.ULTIMO_BATEDOR = None
        self.PASSES_CONSECUTIVOS = 0
        self.RODADA_NUM = 0
        self.PEDIDOS_REINICIO = set()
        self.GALO_CHALLENGE = None
        self.PEDIDOS_UNDO = set()
        self.PEDIDOS_FECHADO = set() 
        self.ESTADO_ANTERIOR = {} 
        self.PLAYER_READY_STATUS = set() 
        self.PONTUACAO_AUTOMATICA = True
        self.JOGADORES_BOTS = set()
        self.BOT_NIVEIS = {}
        self.HISTORICO_ESTADOS = [] 
        self.PILHA_REDO = []        
        self.LOG_PONTOS_ATUAL = []
        # Estado de Nomes (também por sala)
        self.DISPLAY_TEAM_NAMES = {'A': 'Time A', 'B': 'Time B'} 
        self.DISPLAY_NAMES = {} # Mapeia 'P1 (Time A)' -> 'Nome do Jogador'

class Room:
    """Armazena o estado de uma sala, incluindo seus jogadores e seu jogo."""
    def __init__(self, room_id, nome, senha, dono_sid):
        self.room_id = room_id
        self.nome = nome
        self.senha = senha
        self.dono_sid = dono_sid
        # Mapeia SID -> {'nome': str, 'slot': str | None}
        self.players = {} 
        self.game_state = GameState()

# ---------------------------
# Constantes do Jogo (não mudam)
# ---------------------------
PONTOS_PASSE_SIMPLES = 20
PONTOS_PASSE_GERAL = 50
PONTOS_BATIDA_CARROCA = 20
META_PONTOS_JOGO = 200
PECA_INICIAL = (6, 6)
PONTOS_AJUSTE_PLACAR = 5 
PONTOS_GALO_SUCESSO = 50
PONTOS_GALO_FALHA = 20

# ---------------------------
# Utilitários (Idênticos)
# ---------------------------
def criar_pecas():
    pecas = []
    for i in range(7):
        for j in range(i, 7):
            pecas.append(tuple(sorted((i, j))))
    return list(set(pecas))

def peca_para_str(peca):
    if peca is None: return "[?|?]"
    try:
        return f"[{peca[0]}|{peca[1]}]"
    except IndexError:
        return "[?|?]"

def somar_pecas_mao(mao):
    return sum(a + b for (a, b) in mao)

def arredondar_para_menor_multiplo_de_5(x):
    return x - (x % 5)

def eh_carroca(peca):
    return peca is not None and peca[0] == peca[1]

def obter_time(nome_jogador):
    return 'A' if 'Time A' in nome_jogador else 'B'

def obter_adversario(time_jogador):
    return 'B' if time_jogador == 'A' else 'A'

def time_do_jogador(nome):
    return 'A' if 'Time A' in nome else 'B'

# ---------------------------
# Lógica da IA (BOT) - (Idêntica)
# ---------------------------
def obter_jogada_bot(mao, jogadas_possiveis, nivel, tabuleiro_atual, rodada_num):
    if not jogadas_possiveis:
        return (None, "Você não tem jogadas, deve passar.")

    random.shuffle(jogadas_possiveis) 

    if nivel == 'Facil':
        return (jogadas_possiveis[0], "Esta é uma jogada aleatória (Nível Fácil).")

    if nivel == 'Medio':
        melhor_jogada = None
        melhor_razao = ""
        max_pontos = -1 

        for jogada in jogadas_possiveis:
            peca, ponta, peca_orientada = jogada
            
            tab_copia = copy.deepcopy(tabuleiro_atual)
            tab_copia.jogar(peca, ponta, peca_orientada, nome_jogador="BOT_SIMUL")
            tab_copia.checar_transicao_fase() 
            pontos = tab_copia.calcular_pontos_atuais() 

            if pontos > max_pontos:
                max_pontos = pontos
                melhor_jogada = jogada
                melhor_razao = f"Esta jogada marca {pontos} pontos!"

        if max_pontos <= 0:
            return (jogadas_possiveis[0], "Nenhuma jogada marca pontos. Esta é uma jogada aleatória segura (Nível Médio).")
        
        return (melhor_jogada, melhor_razao)
    
    if nivel == 'Dificil':
        print("Bot Nível Difícil ativado (usando Nível Médio como fallback)")
        decisao, razao = obter_jogada_bot(mao, jogadas_possiveis, 'Medio', tabuleiro_atual, rodada_num)
        razao += " (Nível Difícil ainda em implementação)."
        return (decisao, razao)

    return (jogadas_possiveis[0], "Nível de IA desconhecido, jogando aleatoriamente.")

# -----------------------------------------------
# Lógica do Servidor (AGORA REFATORADA POR SALA)
# -----------------------------------------------

# --- Funções de Histórico (Refatoradas) ---

def capturar_estado_atual(game_state):
    """Cria um 'snapshot' profundo do estado atual do jogo (de uma sala)."""
    return {
        'MAOS': copy.deepcopy(game_state.MAOS),
        'TABULEIRO_GLOBAL': copy.deepcopy(game_state.TABULEIRO_GLOBAL),
        'PLACAR': copy.deepcopy(game_state.PLACAR),
        'JOGADOR_ATUAL_IDX': game_state.JOGADOR_ATUAL_IDX,
        'PASSES_CONSECUTIVOS': game_state.PASSES_CONSECUTIVOS,
        'GALO_CHALLENGE': copy.deepcopy(game_state.GALO_CHALLENGE),
        'PEDIDOS_FECHADO': copy.deepcopy(game_state.PEDIDOS_FECHADO),
        'LOG_PONTOS_ATUAL': copy.deepcopy(game_state.LOG_PONTOS_ATUAL),
        'ULTIMO_BATEDOR': game_state.ULTIMO_BATEDOR,
        'DISPLAY_NAMES': copy.deepcopy(game_state.DISPLAY_NAMES),
        'DISPLAY_TEAM_NAMES': copy.deepcopy(game_state.DISPLAY_TEAM_NAMES)
    }

def restaurar_estado_completo(game_state, estado):
    """Restaura o estado global (de uma sala) a partir de um snapshot."""
    game_state.MAOS = estado['MAOS']
    game_state.TABULEIRO_GLOBAL = estado['TABULEIRO_GLOBAL']
    game_state.PLACAR = estado['PLACAR']
    game_state.JOGADOR_ATUAL_IDX = estado['JOGADOR_ATUAL_IDX']
    game_state.PASSES_CONSECUTIVOS = estado['PASSES_CONSECUTIVOS']
    game_state.GALO_CHALLENGE = estado['GALO_CHALLENGE']
    game_state.PEDIDOS_FECHADO = estado['PEDIDOS_FECHADO']
    game_state.LOG_PONTOS_ATUAL = estado['LOG_PONTOS_ATUAL']
    game_state.ULTIMO_BATEDOR = estado['ULTIMO_BATEDOR']
    game_state.DISPLAY_NAMES = estado['DISPLAY_NAMES']
    game_state.DISPLAY_TEAM_NAMES = estado['DISPLAY_TEAM_NAMES']
    
def salvar_estado_historico(game_state, limpar_redo=False):
    """Salva o estado atual na pilha de Undo (de uma sala)."""
    if not game_state.JOGADORES_BOTS: 
        return
        
    estado_atual = capturar_estado_atual(game_state)
    game_state.HISTORICO_ESTADOS.append(estado_atual)
    
    if limpar_redo:
        game_state.PILHA_REDO.clear()

# --- Funções de Jogo (Refatoradas) ---

def enviar_estado_para_sala(room_id, mensagem=""):
    """Envia o estado completo do jogo para todos os jogadores NAQUELA SALA."""
    
    room = ACTIVE_ROOMS.get(room_id)
    if not room:
        return # Sala não existe mais

    game_state = room.game_state
    
    galo_challenge_serial_val = None
    if game_state.GALO_CHALLENGE:
        galo_challenge_serial_val = {
            'jogador': game_state.GALO_CHALLENGE['jogador'],
            'time': game_state.GALO_CHALLENGE['time'],
            'confirmados': list(game_state.GALO_CHALLENGE['confirmados']) 
        }
    
    display_jogador_da_vez = "Aguardando..."
    if game_state.RODADA_NUM > 0 and game_state.JOGADOR_ATUAL_IDX < len(game_state.JOGADORES_NA_ORDEM):
        internal_jogador_da_vez = game_state.JOGADORES_NA_ORDEM[game_state.JOGADOR_ATUAL_IDX]
        display_jogador_da_vez = game_state.DISPLAY_NAMES.get(internal_jogador_da_vez, internal_jogador_da_vez)

    # Constrói o Dicionário de Nomes (P1 -> Nome) a partir dos players
    game_state.DISPLAY_NAMES = {}
    for sid, p_data in room.players.items():
        if p_data['slot']:
            game_state.DISPLAY_NAMES[p_data['slot']] = p_data['nome']

    estado_jogo = {
        "mesa": {
            "centro": game_state.TABULEIRO_GLOBAL.centro,
            "pontas_jogadas": game_state.TABULEIRO_GLOBAL.pontas_jogadas,
            "valores_pontas": game_state.TABULEIRO_GLOBAL.valores_pontas_abertas, 
            "estado_mesa": game_state.TABULEIRO_GLOBAL.estado,
            "orientacao_centro": game_state.TABULEIRO_GLOBAL.orientacao_centro 
        },
        "placar": game_state.PLACAR,
        "jogador_da_vez": display_jogador_da_vez, 
        "mensagem": mensagem,
        "pedidos_reinicio": list(game_state.PEDIDOS_REINICIO),
        "galo_challenge": galo_challenge_serial_val,
        "pedidos_undo": list(game_state.PEDIDOS_UNDO),
        "pedidos_fechado": list(game_state.PEDIDOS_FECHADO), 
        "pode_anular": bool(game_state.ESTADO_ANTERIOR),
        "rodada_num": game_state.RODADA_NUM,
        "jogadores_prontos": list(game_state.PLAYER_READY_STATUS),
        "display_team_names": game_state.DISPLAY_TEAM_NAMES,
        "display_names": game_state.DISPLAY_NAMES,
        "is_modo_treino": bool(game_state.JOGADORES_BOTS), 
        "pontuacao_automatica": game_state.PONTUACAO_AUTOMATICA,
        "pode_voltar": bool(game_state.JOGADORES_BOTS and len(game_state.HISTORICO_ESTADOS) > 0),
        "pode_avancar": bool(game_state.JOGADORES_BOTS and len(game_state.PILHA_REDO) > 0)
    }
    
    # Envia o estado geral para a sala
    socketio.emit('atualizar_estado', estado_jogo, room=room_id)
    
    # Envia mãos e jogadas apenas para jogadores humanos (iterando os SIDs da sala)
    for sid, p_data in room.players.items():
        nome_jogador_slot = p_data.get('slot')
        if not nome_jogador_slot: # É espectador
            continue
            
        if nome_jogador_slot not in game_state.MAOS: 
            continue
            
        if nome_jogador_slot in game_state.JOGADORES_BOTS: 
            continue 

        jogadas_possiveis = game_state.TABULEIRO_GLOBAL.obter_jogadas_possiveis(
            game_state.MAOS[nome_jogador_slot],
            game_state.RODADA_NUM
        )
        socketio.emit('sua_mao', {
            "mao": game_state.MAOS[nome_jogador_slot],
            "jogadas_possiveis": jogadas_possiveis
        }, room=sid)

def proximo_turno(game_state):
    game_state.JOGADOR_ATUAL_IDX = (game_state.JOGADOR_ATUAL_IDX + 1) % 4
    return game_state.JOGADORES_NA_ORDEM[game_state.JOGADOR_ATUAL_IDX]

def iniciar_nova_rodada(room_id):
    room = ACTIVE_ROOMS.get(room_id)
    if not room: return
    game_state = room.game_state

    game_state.PEDIDOS_REINICIO = set()
    game_state.GALO_CHALLENGE = None
    game_state.PEDIDOS_UNDO = set()
    game_state.PEDIDOS_FECHADO = set() 
    if not game_state.JOGADORES_BOTS:
        game_state.PLAYER_READY_STATUS = set() 
        
    game_state.ESTADO_ANTERIOR = {} 
    game_state.RODADA_NUM += 1
    game_state.PASSES_CONSECUTIVOS = 0
    game_state.TABULEIRO_GLOBAL.reset()
    
    game_state.HISTORICO_ESTADOS.clear()
    game_state.PILHA_REDO.clear()
    game_state.LOG_PONTOS_ATUAL.clear()
    
    while True:
        pecas = criar_pecas()
        embaralhadas = random.sample(pecas, len(pecas))
        game_state.MAOS = {
            'P1 (Time A)': sorted(embaralhadas[0:7]),
            'P2 (Time B)': sorted(embaralhadas[7:14]),
            'P3 (Time A)': sorted(embaralhadas[14:21]),
            'P4 (Time B)': sorted(embaralhadas[21:28])
        }
        
        precisa_redistribuir = False
        for mao in game_state.MAOS.values():
            if sum(1 for p in mao if eh_carroca(p)) >= 5:
                precisa_redistribuir = True
                break
        if not precisa_redistribuir:
            break
            
    if game_state.RODADA_NUM == 1 or not game_state.ULTIMO_BATEDOR:
        idx_saida = -1
        for i, nome in enumerate(game_state.JOGADORES_NA_ORDEM):
            if PECA_INICIAL in game_state.MAOS[nome]:
                game_state.JOGADOR_ATUAL_IDX = i
                idx_saida = i
                break
        if idx_saida == -1:
             game_state.JOGADOR_ATUAL_IDX = 0
             idx_saida = 0
             
        display_nome_saida = game_state.DISPLAY_NAMES.get(game_state.JOGADORES_NA_ORDEM[idx_saida], game_state.JOGADORES_NA_ORDEM[idx_saida])
        enviar_estado_para_sala(room_id, f"Rodada {game_state.RODADA_NUM} começa. {display_nome_saida} sai com a [6|6].")
    else:
        game_state.JOGADOR_ATUAL_IDX = game_state.JOGADORES_NA_ORDEM.index(game_state.ULTIMO_BATEDOR)
        display_nome_saida = game_state.DISPLAY_NAMES.get(game_state.ULTIMO_BATEDOR, game_state.ULTIMO_BATEDOR)
        enviar_estado_para_sala(room_id, f"Rodada {game_state.RODADA_NUM} começa. {display_nome_saida} (quem bateu) inicia.")

    salvar_estado_historico(game_state, limpar_redo=True)
    checar_e_jogar_bot(room_id)


def executar_logica_jogada(room_id, nome_jogador, peca, ponta, declarou_galo):
    room = ACTIVE_ROOMS.get(room_id)
    if not room: return
    game_state = room.game_state
    
    salvar_estado_historico(game_state, limpar_redo=True)
    
    display_nome = game_state.DISPLAY_NAMES.get(nome_jogador, nome_jogador) 
    time_jogador = time_do_jogador(nome_jogador)

    game_state.ESTADO_ANTERIOR = copy.deepcopy({
        'MAOS': game_state.MAOS, 'TABULEIRO_GLOBAL': game_state.TABULEIRO_GLOBAL, 'PLACAR': game_state.PLACAR,
        'JOGADOR_ATUAL_IDX': game_state.JOGADOR_ATUAL_IDX, 'PASSES_CONSECUTIVOS': game_state.PASSES_CONSECUTIVOS,
        'GALO_CHALLENGE': game_state.GALO_CHALLENGE, 'PEDIDOS_FECHADO': game_state.PEDIDOS_FECHADO,
        'DISPLAY_NAMES': game_state.DISPLAY_NAMES, 'DISPLAY_TEAM_NAMES': game_state.DISPLAY_TEAM_NAMES 
    })
    game_state.PEDIDOS_UNDO = set() 
    game_state.PEDIDOS_FECHADO = set() 

    if game_state.GALO_CHALLENGE:
        time_declarou = game_state.GALO_CHALLENGE['time']
        time_adversario = obter_adversario(time_declarou)
        
        if game_state.PONTUACAO_AUTOMATICA: 
            game_state.PLACAR[time_adversario] += PONTOS_GALO_FALHA
            
            log_data = { 'nome': f"Time {time_adversario} (Galo Falho)", 'pontos': PONTOS_GALO_FALHA }
            socketio.emit('nova_pontuacao_log', log_data, room=room_id)
            game_state.LOG_PONTOS_ATUAL.append(log_data) 
            
        mensagem_global = f"!!! GALO FALSO! {display_nome} jogou! Time {time_adversario} ganha {PONTOS_GALO_FALHA} pontos." 
        game_state.GALO_CHALLENGE = None 
        socketio.emit('mensagem_servidor', mensagem_global, room=room_id)
    
    jogadas_possiveis = game_state.TABULEIRO_GLOBAL.obter_jogadas_possiveis(
        game_state.MAOS[nome_jogador], game_state.RODADA_NUM
    )
    jogada_encontrada = None
    for j in jogadas_possiveis:
        if (tuple(sorted(j[0])) == tuple(sorted(peca))) and j[1] == ponta:
            jogada_encontrada = j
            break
            
    if not jogada_encontrada:
        print(f"ERRO: Jogada inválida recebida de {nome_jogador}.")
        if game_state.JOGADORES_BOTS: game_state.HISTORICO_ESTADOS.pop()
        
        # Encontra o SID do jogador pelo slot
        sid_jogador = None
        for sid, p_data in room.players.items():
            if p_data['slot'] == nome_jogador:
                sid_jogador = sid
                break
        if sid_jogador and nome_jogador not in game_state.JOGADORES_BOTS:
            emit('erro', {'mensagem': 'Jogada inválida!'}, room=sid_jogador)
        return
        
    peca_original, ponta_valida, peca_orientada = jogada_encontrada
    
    game_state.MAOS[nome_jogador].remove(peca_original)
    sucesso, msg_jogada = game_state.TABULEIRO_GLOBAL.jogar(peca_original, ponta_valida, peca_orientada, nome_jogador=nome_jogador)
    
    game_state.PASSES_CONSECUTIVOS = 0
    mensagem_global = f"{display_nome} jogou {peca_para_str(peca_original)}." 
    
    aviso_transicao = game_state.TABULEIRO_GLOBAL.checar_transicao_fase()
    if aviso_transicao:
        mensagem_global += " " + aviso_transicao

    pontos_ganhos = 0
    pontos_calculados = game_state.TABULEIRO_GLOBAL.calcular_pontos_atuais()
        
    if game_state.PONTUACAO_AUTOMATICA: 
        pontos_ganhos = pontos_calculados
        
    if pontos_ganhos > 0:
        game_state.PLACAR[time_jogador] += pontos_ganhos
        mensagem_global += f" *** {display_nome} ({time_jogador}) marcou {pontos_ganhos} pontos! ***" 
        
        log_data = { 'nome': display_nome, 'pontos': pontos_ganhos }
        socketio.emit('nova_pontuacao_log', log_data, room=room_id)
        game_state.LOG_PONTOS_ATUAL.append(log_data) 

    if declarou_galo and not game_state.GALO_CHALLENGE:
        game_state.GALO_CHALLENGE = {
            'jogador': nome_jogador,
            'time': time_jogador,
            'confirmados': set()
        }
        mensagem_global += f" --- {display_nome} ({time_jogador}) declarou GALO! ---"
        socketio.emit('mostrar_animacao', {'tipo': 'galo'}, room=room_id)

    if not game_state.MAOS[nome_jogador]:
        mensagem_global += f" >>> BATEU! {display_nome} venceu a rodada! <<<" 
        game_state.ULTIMO_BATEDOR = nome_jogador
        
        pontos_garagem = 0
        time_adversario = obter_adversario(time_jogador)
        for nome_adv in game_state.JOGADORES_NA_ORDEM:
            if time_do_jogador(nome_adv) == time_adversario:
                pontos_garagem += somar_pecas_mao(game_state.MAOS[nome_adv])
        pontos_garagem_arredondado = arredondar_para_menor_multiplo_de_5(pontos_garagem)

        if pontos_garagem_arredondado > 0:
            if game_state.PONTUACAO_AUTOMATICA: 
                game_state.PLACAR[time_jogador] += pontos_garagem_arredondado
                
                log_data = { 'nome': f"Time {time_jogador} (Garagem)", 'pontos': pontos_garagem_arredondado }
                socketio.emit('nova_pontuacao_log', log_data, room=room_id)
                game_state.LOG_PONTOS_ATUAL.append(log_data) 
            mensagem_global += f" Time {time_jogador} marcou {pontos_garagem_arredondado} pontos de garagem (Mãos: {pontos_garagem})!"
        
        if eh_carroca(peca_original):
             if game_state.PONTUACAO_AUTOMATICA: 
                game_state.PLACAR[time_jogador] += PONTOS_BATIDA_CARROCA
                
                log_data = { 'nome': f"Time {time_jogador} (Batida Carroça)", 'pontos': PONTOS_BATIDA_CARROCA }
                socketio.emit('nova_pontuacao_log', log_data, room=room_id)
                game_state.LOG_PONTOS_ATUAL.append(log_data) 
             mensagem_global += f" BATIDA COM CARROÇA! +{PONTOS_BATIDA_CARROCA} pontos!"

        enviar_estado_para_sala(room_id, mensagem_global)
        socketio.sleep(5) 
        iniciar_nova_rodada(room_id) 
        return

    proximo_turno(game_state)
    enviar_estado_para_sala(room_id, mensagem_global)
    checar_e_jogar_bot(room_id) 

def executar_logica_passe(room_id, nome_jogador):
    room = ACTIVE_ROOMS.get(room_id)
    if not room: return
    game_state = room.game_state

    salvar_estado_historico(game_state, limpar_redo=True)

    display_nome = game_state.DISPLAY_NAMES.get(nome_jogador, nome_jogador) 
    time_jogador = time_do_jogador(nome_jogador)

    game_state.ESTADO_ANTERIOR = copy.deepcopy({
        'MAOS': game_state.MAOS, 'TABULEIRO_GLOBAL': game_state.TABULEIRO_GLOBAL, 'PLACAR': game_state.PLACAR,
        'JOGADOR_ATUAL_IDX': game_state.JOGADOR_ATUAL_IDX, 'PASSES_CONSECUTIVOS': game_state.PASSES_CONSECUTIVOS,
        'GALO_CHALLENGE': game_state.GALO_CHALLENGE, 'PEDIDOS_FECHADO': game_state.PEDIDOS_FECHADO,
        'DISPLAY_NAMES': game_state.DISPLAY_NAMES, 'DISPLAY_TEAM_NAMES': game_state.DISPLAY_TEAM_NAMES 
    })
    game_state.PEDIDOS_UNDO = set()
    game_state.PEDIDOS_FECHADO = set() 
    
    jogadas_possiveis = game_state.TABULEIRO_GLOBAL.obter_jogadas_possiveis(
        game_state.MAOS[nome_jogador], game_state.RODADA_NUM
    )
    
    if game_state.GALO_CHALLENGE:
        if jogadas_possiveis:
            time_declarou = game_state.GALO_CHALLENGE['time']
            time_adversario = obter_adversario(time_declarou)
            
            if game_state.PONTUACAO_AUTOMATICA: 
                game_state.PLACAR[time_adversario] += PONTOS_GALO_FALHA
                
                log_data = { 'nome': f"Time {time_adversario} (Galo Falho)", 'pontos': PONTOS_GALO_FALHA }
                socketio.emit('nova_pontuacao_log', log_data, room=room_id)
                game_state.LOG_PONTOS_ATUAL.append(log_data) 
                
            mensagem_global = f"!!! GALO FALSO! {display_nome} passou com pedra na mão! Time {time_adversario} ganha {PONTOS_GALO_FALHA} pontos." 
            
            game_state.GALO_CHALLENGE = None
            enviar_estado_para_sala(room_id, mensagem_global)
            
            if game_state.JOGADORES_BOTS: game_state.HISTORICO_ESTADOS.pop()
            
            sid_jogador = None
            for sid, p_data in room.players.items():
                if p_data['slot'] == nome_jogador:
                    sid_jogador = sid
                    break
            if sid_jogador and nome_jogador not in game_state.JOGADORES_BOTS:
                emit('erro', {'mensagem': 'Passe ilegal! Você tem uma jogada.'}, room=sid_jogador)
            return
        else:
            game_state.GALO_CHALLENGE['confirmados'].add(nome_jogador)
            mensagem_global = f"{display_nome} passou. (Galo {len(game_state.GALO_CHALLENGE['confirmados'])}/3)" 
            
            if len(game_state.GALO_CHALLENGE['confirmados']) == 3:
                time_declarou = game_state.GALO_CHALLENGE['time']
                if game_state.PONTUACAO_AUTOMATICA: 
                    game_state.PLACAR[time_declarou] += PONTOS_GALO_SUCESSO
                    
                    log_data = { 'nome': f"Time {time_declarou} (Galo Sucesso)", 'pontos': PONTOS_GALO_SUCESSO }
                    socketio.emit('nova_pontuacao_log', log_data, room=room_id)
                    game_state.LOG_PONTOS_ATUAL.append(log_data) 
                mensagem_global = f"*** GALO CONFIRMADO! *** Time {time_declarou} ganha {PONTOS_GALO_SUCESSO} pontos."
                game_state.GALO_CHALLENGE = None
            
            proximo_turno(game_state)
            enviar_estado_para_sala(room_id, mensagem_global)
            checar_e_jogar_bot(room_id)
            return

    if jogadas_possiveis:
        adversario = obter_adversario(time_jogador)
        game_state.PLACAR[adversario] = META_PONTOS_JOGO 
        enviar_estado_para_sala(room_id, f"!!! INFRAÇÃO: {display_nome} passou com pedra na mão! Time {adversario} vence o confronto!") 
        if game_state.JOGADORES_BOTS: game_state.HISTORICO_ESTADOS.pop()
        return

    socketio.emit('mostrar_animacao', { 'tipo': 'passe', 'nome': display_nome }, room=room_id)
        
    game_state.PASSES_CONSECUTIVOS += 1
    mensagem_global = f"{display_nome} passou a vez." 
    
    adversario = obter_adversario(time_jogador)
    
    if game_state.PONTUACAO_AUTOMATICA:
        game_state.PLACAR[adversario] += PONTOS_PASSE_SIMPLES
        mensagem_global += f" Time {adversario} ganha {PONTOS_PASSE_SIMPLES} pontos."
        
        log_data = { 'nome': f"Time {adversario} (Passe)", 'pontos': PONTOS_PASSE_SIMPLES }
        socketio.emit('nova_pontuacao_log', log_data, room=room_id)
        game_state.LOG_PONTOS_ATUAL.append(log_data) 
    else:
         mensagem_global += f" Time {adversario} deveria ganhar {PONTOS_PASSE_SIMPLES} pontos (Auto-Score OFF)."

    if game_state.PASSES_CONSECUTIVOS >= 4:
        mensagem_global += " >>> PASSE GERAL (GALO AUTOMÁTICO)! <<<"
        
        pontos_time_a = 0
        pontos_time_b = 0
        for nome, mao in game_state.MAOS.items():
            if time_do_jogador(nome) == 'A':
                pontos_time_a += somar_pecas_mao(mao)
            else:
                pontos_time_b += somar_pecas_mao(mao)

        if pontos_time_a < pontos_time_b:
            ganho = arredondar_para_menor_multiplo_de_5(pontos_time_b)
            if game_state.PONTUACAO_AUTOMATICA: 
                game_state.PLACAR['A'] += ganho
                
                log_data = { 'nome': "Time A (Passe Geral)", 'pontos': ganho }
                socketio.emit('nova_pontuacao_log', log_data, room=room_id)
                game_state.LOG_PONTOS_ATUAL.append(log_data) 
            mensagem_global += f" Garagem: Time A ({pontos_time_a}) ganha {ganho} pontos do Time B ({pontos_time_b})."
        elif pontos_time_b < pontos_time_a:
            ganho = arredondar_para_menor_multiplo_de_5(pontos_time_a)
            if game_state.PONTUACAO_AUTOMATICA: 
                game_state.PLACAR['B'] += ganho
                
                log_data = { 'nome': "Time B (Passe Geral)", 'pontos': ganho }
                socketio.emit('nova_pontuacao_log', log_data, room=room_id)
                game_state.LOG_PONTOS_ATUAL.append(log_data) 
            mensagem_global += f" Garagem: Time B ({pontos_time_b}) ganha {ganho} pontos do Time A ({pontos_time_a})."
        else:
            mensagem_global += " Garagem empatada. Ninguém pontua."

        game_state.ULTIMO_BATEDOR = None 
        
        enviar_estado_para_sala(room_id, mensagem_global)
        socketio.sleep(5)
        iniciar_nova_rodada(room_id) 
        return

    proximo_turno(game_state)
    enviar_estado_para_sala(room_id, mensagem_global)
    checar_e_jogar_bot(room_id)


def checar_e_jogar_bot(room_id):
    room = ACTIVE_ROOMS.get(room_id)
    if not room: return
    game_state = room.game_state

    if not game_state.JOGADORES_BOTS: 
        return

    nome_jogador_atual = game_state.JOGADORES_NA_ORDEM[game_state.JOGADOR_ATUAL_IDX]
    
    if nome_jogador_atual in game_state.JOGADORES_BOTS:
        display_nome = game_state.DISPLAY_NAMES.get(nome_jogador_atual, nome_jogador_atual)
        print(f"Turno do Bot: {display_nome} na sala {room_id}")
        
        enviar_estado_para_sala(room_id, f"{display_nome} está pensando...")
        socketio.sleep(1.5) 
        
        mao_bot = game_state.MAOS.get(nome_jogador_atual)
        if mao_bot is None:
            print(f"ERRO: Bot {nome_jogador_atual} não tem mão.")
            return

        jogadas_possiveis = game_state.TABULEIRO_GLOBAL.obter_jogadas_possiveis(mao_bot, game_state.RODADA_NUM)
        nivel_bot = game_state.BOT_NIVEIS.get(nome_jogador_atual, 'Facil')
        
        decisao, razao = obter_jogada_bot(
            mao_bot, jogadas_possiveis, nivel_bot, 
            game_state.TABULEIRO_GLOBAL, game_state.RODADA_NUM
        )

        if decisao is None:
            print(f"[BOT] {display_nome} (Nível {nivel_bot}) decidiu PASSAR. Razão: {razao}")
            executar_logica_passe(room_id, nome_jogador_atual)
        else:
            peca, ponta, _ = decisao 
            print(f"[BOT] {display_nome} (Nível {nivel_bot}) decidiu JOGAR {peca} em {ponta}. Razão: {razao}")
            executar_logica_jogada(room_id, nome_jogador_atual, peca, ponta, declarou_galo=False)

def reset_room_state(room_id, mensagem_reload=""):
    """Reseta o JOGO de uma sala, mas não deleta a sala (volta ao lobby de slots)."""
    room = ACTIVE_ROOMS.get(room_id)
    if not room: return

    print(f"--- RESETANDO ESTADO DO JOGO DA SALA: {room_id} ---")

    # (V28) Se SIDs forem fornecidos, avisa para eles recarregarem
    sids_to_reload = []
    if mensagem_reload:
        sids_to_reload = list(room.players.keys())
        print(f"Forçando reload para SIDs: {sids_to_reload}")
        for sid in sids_to_reload:
            emit('force_reload', {'mensagem': mensagem_reload}, room=sid)

    # Cria um novo estado de jogo limpo
    room.game_state = GameState()
    
    # Mas mantém os jogadores (SIDs) na sala, resetando seus slots e nomes
    # (Exceto se for reload, aí o disconnect cuida)
    if not sids_to_reload:
        # Volta todos a serem espectadores
        novos_nomes = {}
        for sid, p_data in room.players.items():
            p_data['slot'] = None
            # Mantém o nome que o jogador usou
            novos_nomes[sid] = {'nome': p_data['nome'], 'slot': None}
        
        room.players = novos_nomes
        enviar_estado_para_sala(room_id, "O jogo foi resetado. Escolham seus lugares novamente.")

# ---------------------------
# Rotas Flask e Eventos SocketIO
# ---------------------------

@app.route('/')
def index():
    # O index.html agora precisa de JS para mostrar o lobby de salas
    return render_template('index.html')

def get_lobby_list():
    """Cria uma lista de salas segura para enviar ao cliente (sem senhas)."""
    lobby_list = []
    for room_id, room in ACTIVE_ROOMS.items():
        lobby_list.append({
            'id': room.room_id,
            'nome': room.nome,
            'tem_senha': bool(room.senha),
            'players': len(room.players),
            'em_jogo': (room.game_state.RODADA_NUM > 0)
        })
    return lobby_list

@socketio.on('connect')
def handle_connect():
    print(f"Novo cliente conectou (SID: {request.sid}). Enviando lista de salas.")
    # Envia o lobby principal para o novo cliente
    emit('atualizar_lista_salas', get_lobby_list(), room=request.sid)

@socketio.on('disconnect')
def handle_disconnect():
    sid = request.sid
    print(f"Cliente desconectou (SID: {sid}).")
    
    # Encontra a sala da qual o jogador está saindo
    room_id = PLAYER_TO_ROOM_MAP.get(sid)
    if not room_id:
        print("Era um espectador do lobby principal.")
        return

    room = ACTIVE_ROOMS.get(room_id)
    if not room:
        print(f"Jogador {sid} estava em uma sala {room_id} que não existe mais.")
        return
        
    # Remove o jogador do mapa global e da sala
    del PLAYER_TO_ROOM_MAP[sid]
    player_data = room.players.pop(sid, {})
    player_nome = player_data.get('nome', 'Jogador')
    player_slot = player_data.get('slot')

    print(f"{player_nome} ({sid}) saiu da sala {room_id}.")

    # Se a sala ficar vazia, delete-a
    if len(room.players) == 0:
        del ACTIVE_ROOMS[room_id]
        print(f"Sala {room_id} está vazia e foi deletada.")
        # Avisa o lobby principal que a sala sumiu
        socketio.emit('atualizar_lista_salas', get_lobby_list())
        return

    # Se o jogo estava em andamento, resete-o
    if room.game_state.RODADA_NUM > 0 or room.game_state.JOGADORES_BOTS:
        print(f"Jogo na sala {room_id} resetado devido à saída de {player_nome}.")
        # (Opcional: forçar reload de todos)
        # reset_room_state(room_id, f"{player_nome} saiu. O jogo foi resetado.")
        # Ou apenas voltar ao lobby da sala:
        reset_room_state(room_id)
        enviar_estado_para_sala(room_id, f"{player_nome} saiu. O jogo foi resetado.")
    else:
        # Apenas atualiza o lobby da sala (slots)
        if player_slot and player_slot in room.game_state.DISPLAY_NAMES:
            del room.game_state.DISPLAY_NAMES[player_slot]
            
        if player_slot and player_slot in room.game_state.PLAYER_READY_STATUS:
             room.game_state.PLAYER_READY_STATUS.discard(player_slot)
             
        enviar_estado_para_sala(room_id, f"'{player_nome}' saiu do slot {player_slot}.")

    # Atualiza a contagem de jogadores no lobby principal
    socketio.emit('atualizar_lista_salas', get_lobby_list())


# --- NOVOS EVENTOS DE LOBBY ---

@socketio.on('criar_sala')
def handle_criar_sala(data):
    sid = request.sid
    nome_sala = data.get('nome_sala', '').strip()
    senha = data.get('senha', None)
    
    if not nome_sala:
        return emit('erro_lobby', {'mensagem': 'Nome da sala não pode ser vazio.'}, room=sid)
    
    if nome_sala in ACTIVE_ROOMS:
        return emit('erro_lobby', {'mensagem': 'Uma sala com esse nome já existe.'}, room=sid)
        
    if sid in PLAYER_TO_ROOM_MAP:
        return emit('erro_lobby', {'mensagem': 'Você já está em outra sala.'}, room=sid)

    # Cria a nova sala
    nova_sala = Room(room_id=nome_sala, nome=nome_sala, senha=senha, dono_sid=sid)
    ACTIVE_ROOMS[nome_sala] = nova_sala
    
    print(f"Sala '{nome_sala}' criada por {sid}.")
    
    # Avisa todos no lobby principal sobre a nova sala
    socketio.emit('atualizar_lista_salas', get_lobby_list())
    
    # Manda o criador entrar na sala
    handle_entrar_sala({'nome_sala': nome_sala, 'senha': senha})

@socketio.on('entrar_sala')
def handle_entrar_sala(data):
    sid = request.sid
    nome_sala = data.get('nome_sala')
    senha_fornecida = data.get('senha', None)

    if sid in PLAYER_TO_ROOM_MAP:
        return emit('erro_lobby', {'mensagem': 'Você já está em outra sala.'}, room=sid)

    room = ACTIVE_ROOMS.get(nome_sala)
    if not room:
        return emit('erro_lobby', {'mensagem': 'Sala não encontrada.'}, room=sid)

    if room.senha and room.senha != senha_fornecida:
        return emit('erro_lobby', {'mensagem': 'Senha incorreta.'}, room=sid)
        
    if len(room.players) >= 4 and room.game_state.RODADA_NUM > 0:
        # TODO: Permitir espectadores
        return emit('erro_lobby', {'mensagem': 'Sala cheia e jogo em andamento.'}, room=sid)

    # Sucesso
    PLAYER_TO_ROOM_MAP[sid] = nome_sala
    room.players[sid] = {'nome': f'Jogador_{sid[:4]}', 'slot': None} # Entra como espectador
    join_room(nome_sala)
    
    print(f"Jogador {sid} entrou na sala {nome_sala}.")
    
    # Avisa o cliente que ele entrou e deve mudar do Lobby Principal para o Lobby da Sala
    emit('entrou_na_sala', {'nome_sala': nome_sala}, room=sid)
    
    # Envia o estado atual da sala (lobby de slots) para o novo jogador
    enviar_estado_para_sala(nome_sala)
    
    # Atualiza a contagem de players no lobby principal
    socketio.emit('atualizar_lista_salas', get_lobby_list())

@socketio.on('sair_da_sala')
def handle_sair_da_sala():
    # Isso é o mesmo que desconectar, mas iniciado pelo cliente
    handle_disconnect()
    # Manda o cliente de volta ao lobby principal
    emit('atualizar_lista_salas', get_lobby_list(), room=request.sid)

@socketio.on('pedir_lista_salas')
def handle_pedir_lista_salas():
    emit('atualizar_lista_salas', get_lobby_list(), room=request.sid)

# --- EVENTOS DE JOGO (AGORA DENTRO DE UMA SALA) ---

@socketio.on('sentar_no_slot')
def handle_sentar_no_slot(data):
    sid = request.sid
    room_id = PLAYER_TO_ROOM_MAP.get(sid)
    if not room_id: return
    
    room = ACTIVE_ROOMS.get(room_id)
    if not room: return
    
    if room.game_state.JOGADORES_BOTS:
        return emit('erro', {'mensagem': 'Um jogo de Modo Treino está em andamento.'}, room=sid)

    slot = data.get('slot') 
    nome = data.get('nome', 'Jogador').strip()

    if not slot or not nome:
        return emit('erro', {'mensagem': 'Nome ou slot inválido.'}, room=sid)

    # Checa se o slot está ocupado
    for p_data in room.players.values():
        if p_data['slot'] == slot:
            return emit('erro', {'mensagem': 'Este lugar já está ocupado.'}, room=sid)

    # Checa se o nome está em uso
    for p_data in room.players.values():
        if p_data['nome'] == nome and p_data['slot'] is not None:
             return emit('erro', {'mensagem': 'Este nome já está em uso.'}, room=sid)
        
    # Senta o jogador
    room.players[sid]['nome'] = nome
    room.players[sid]['slot'] = slot
    room.game_state.DISPLAY_NAMES[slot] = nome
    
    print(f"{nome} (SID: {sid}) sentou no slot {slot} na sala {room_id}")
    
    emit('sentou_com_sucesso', {'slot': slot, 'nome': nome}, room=sid)
    enviar_estado_para_sala(room_id, f"'{nome}' sentou no {slot}.")


@socketio.on('player_ready')
def handle_player_ready(data):
    sid = request.sid
    room_id = PLAYER_TO_ROOM_MAP.get(sid)
    if not room_id: return
    room = ACTIVE_ROOMS.get(room_id)
    if not room: return
    game_state = room.game_state
    
    nome_jogador = room.players.get(sid, {}).get('slot')
    if not nome_jogador: return
    
    display_nome = game_state.DISPLAY_NAMES.get(nome_jogador, nome_jogador)
    if game_state.RODADA_NUM > 0: return 

    ativo = data.get('ativo', False)
    if ativo:
        game_state.PLAYER_READY_STATUS.add(nome_jogador)
    else:
        game_state.PLAYER_READY_STATUS.discard(nome_jogador)
    
    socketio.emit('atualizar_ready_status', list(game_state.PLAYER_READY_STATUS), room=room_id)
    enviar_estado_para_sala(room_id, f"{display_nome} {'está pronto!' if ativo else 'não está pronto'}. ({len(game_state.PLAYER_READY_STATUS)}/4)")
    
    # Checa quantos SIDs tem um slot
    jogadores_sentados = sum(1 for p in room.players.values() if p['slot'])
    
    if jogadores_sentados == 4 and len(game_state.PLAYER_READY_STATUS) == 4 and not game_state.JOGADORES_BOTS:
        socketio.emit('mensagem_servidor', "Todos prontos! Iniciando jogo...", room=room_id)
        socketio.sleep(2)
        iniciar_nova_rodada(room_id) 

@socketio.on('iniciar_modo_treino')
def handle_iniciar_modo_treino(data):
    sid = request.sid
    room_id = PLAYER_TO_ROOM_MAP.get(sid)
    if not room_id: return
    room = ACTIVE_ROOMS.get(room_id)
    if not room: return
    game_state = room.game_state

    nome_humano = data.get('nome', 'Jogador Humano').strip()
    dificuldades = data.get('dificuldades', {}) 
    
    # Checa se a sala tem mais de um jogador humano
    if len(room.players) > 1:
        return emit('erro', {'mensagem': 'Modo treino só pode ser iniciado em uma sala vazia.'}, room=sid)

    # Configura o estado de Jogo para Modo Treino
    game_state.JOGADORES_BOTS = {'P2 (Time B)', 'P3 (Time A)', 'P4 (Time B)'}
    game_state.BOT_NIVEIS = {
        'P2 (Time B)': dificuldades.get('P2', 'Facil').capitalize(),
        'P3 (Time A)': dificuldades.get('P3', 'Medio').capitalize(),
        'P4 (Time B)': dificuldades.get('P4', 'Facil').capitalize()
    }
    
    # Senta o jogador humano
    room.players[sid]['nome'] = nome_humano
    room.players[sid]['slot'] = 'P1 (Time A)'
    
    game_state.DISPLAY_NAMES['P1 (Time A)'] = nome_humano
    game_state.DISPLAY_NAMES['P2 (Time B)'] = f"Bot P2 ({game_state.BOT_NIVEIS['P2 (Time B)']})"
    game_state.DISPLAY_NAMES['P3 (Time A)'] = f"Bot P3 ({game_state.BOT_NIVEIS['P3 (Time A)']})"
    game_state.DISPLAY_NAMES['P4 (Time B)'] = f"Bot P4 ({game_state.BOT_NIVEIS['P4 (Time B)']})"
    
    game_state.PLAYER_READY_STATUS = {'P1 (Time A)', 'P2 (Time B)', 'P3 (Time A)', 'P4 (Time B)'}
    
    print(f"Modo Treino iniciado na sala {room_id} por {nome_humano}")
    
    emit('sentou_com_sucesso', {'slot': 'P1 (Time A)', 'nome': nome_humano}, room=sid)
    socketio.emit('mensagem_servidor', f"Modo Treino iniciado. Você ({nome_humano}) joga com {game_state.DISPLAY_NAMES['P3 (Time A)']}.", room=room_id)
    socketio.sleep(1)
    
    iniciar_nova_rodada(room_id) 

@socketio.on('mudar_nome_time')
def handle_mudar_nome_time(data):
    sid = request.sid
    room_id = PLAYER_TO_ROOM_MAP.get(sid)
    if not room_id: return
    game_state = ACTIVE_ROOMS.get(room_id).game_state
    
    time = data.get('time') 
    novo_nome = data.get('nome', '').strip()

    if time not in ['A', 'B'] or not novo_nome:
        return

    game_state.DISPLAY_TEAM_NAMES[time] = novo_nome
    enviar_estado_para_sala(room_id, f"O nome do Time {time} foi alterado para '{novo_nome}'.")

@socketio.on('resetar_nomes_times')
def handle_resetar_nomes_times():
    sid = request.sid
    room_id = PLAYER_TO_ROOM_MAP.get(sid)
    if not room_id: return
    game_state = ACTIVE_ROOMS.get(room_id).game_state
    
    if game_state.RODADA_NUM == 0:
        game_state.DISPLAY_TEAM_NAMES = {'A': 'Time A', 'B': 'Time B'}
        enviar_estado_para_sala(room_id, "Os nomes dos times foram resetados para o padrão.")

@socketio.on('enviar_chat')
def handle_chat_message(data):
    sid = request.sid
    room_id = PLAYER_TO_ROOM_MAP.get(sid)
    if not room_id: return
    room = ACTIVE_ROOMS.get(room_id)
    if not room: return
    
    player_data = room.players.get(sid)
    if not player_data:
        display_nome = "Espectador"
        time = None
    else:
        display_nome = player_data.get('nome', '??')
        time = time_do_jogador(player_data.get('slot', '')) if player_data.get('slot') else None
        
    mensagem = data.get('mensagem', '')
    if not mensagem:
        return
        
    socketio.emit('mensagem_chat', {
        'nome': display_nome,
        'time': time,
        'mensagem': mensagem
    }, room=room_id)

# --- Eventos de Jogo (Wrappers refatorados) ---

# Função helper para obter o contexto de um evento de jogo
def get_game_context(sid):
    room_id = PLAYER_TO_ROOM_MAP.get(sid)
    if not room_id:
        emit('erro', {'mensagem': 'Você não está em uma sala.'}, room=sid)
        return None, None, None
        
    room = ACTIVE_ROOMS.get(room_id)
    if not room:
        emit('erro', {'mensagem': 'Sua sala não existe mais.'}, room=sid)
        return None, None, None
        
    game_state = room.game_state
    player_data = room.players.get(sid, {})
    nome_jogador_slot = player_data.get('slot')

    if not nome_jogador_slot:
        emit('erro', {'mensagem': 'Você é um espectador.'}, room=sid)
        return None, None, None

    return room, game_state, nome_jogador_slot

@socketio.on('enviar_jogada')
def handle_jogada(data):
    room, game_state, nome_jogador = get_game_context(request.sid)
    if not room: return
        
    if nome_jogador in game_state.JOGADORES_BOTS:
        return emit('erro', {'mensagem': 'Bots não podem ser controlados.'}, room=request.sid)

    if nome_jogador != game_state.JOGADORES_NA_ORDEM[game_state.JOGADOR_ATUAL_IDX]:
        return emit('erro', {'mensagem': 'Não é sua vez!'}, room=request.sid)

    peca = tuple(data.get('peca', []))
    ponta = data.get('ponta')
    if not peca or not ponta:
         return emit('erro', {'mensagem': 'Jogada mal formatada.'}, room=request.sid)
         
    declarou_galo = data.get('declarou_galo', False)
    
    executar_logica_jogada(room.room_id, nome_jogador, peca, ponta, declarou_galo)

@socketio.on('enviar_passe')
def handle_passe(data):
    room, game_state, nome_jogador = get_game_context(request.sid)
    if not room: return
        
    if nome_jogador in game_state.JOGADORES_BOTS:
        return emit('erro', {'mensagem': 'Bots não podem ser controlados.'}, room=request.sid)
        
    if nome_jogador != game_state.JOGADORES_NA_ORDEM[game_state.JOGADOR_ATUAL_IDX]:
        return emit('erro', {'mensagem': 'Não é sua vez!'}, room=request.sid)
    
    executar_logica_passe(room.room_id, nome_jogador)

@socketio.on('pedir_dica')
def handle_pedir_dica():
    room, game_state, nome_jogador = get_game_context(request.sid)
    if not room: return

    if not game_state.JOGADORES_BOTS:
        return emit('erro', {'mensagem': 'Dicas só estão disponíveis no Modo Treino.'}, room=request.sid)
        
    if nome_jogador != game_state.JOGADORES_NA_ORDEM[game_state.JOGADOR_ATUAL_IDX]:
        return 

    mao = game_state.MAOS.get(nome_jogador)
    if not mao:
        return
        
    jogadas_possiveis = game_state.TABULEIRO_GLOBAL.obter_jogadas_possiveis(mao, game_state.RODADA_NUM)
    
    decisao, razao = obter_jogada_bot(mao, jogadas_possiveis, 'Medio', game_state.TABULEIRO_GLOBAL, game_state.RODADA_NUM)
    
    if decisao is None:
        emit('mostrar_dica', {'peca': 'N/A', 'ponta': 'PASSAR', 'razao': razao}, room=request.sid)
    else:
        peca_str = peca_para_str(decisao[0])
        ponta_str = decisao[1]
        emit('mostrar_dica', {'peca': peca_str, 'ponta': ponta_str, 'razao': razao}, room=request.sid)

@socketio.on('pedir_reinicio')
def handle_reinicio(data):
    room, game_state, nome_jogador = get_game_context(request.sid)
    if not room: return
    
    display_nome = game_state.DISPLAY_NAMES.get(nome_jogador, "Jogador")

    if game_state.JOGADORES_BOTS:
        print(f"{display_nome} reiniciou o Modo Treino na sala {room.room_id}.")
        reset_room_state(room.room_id, f"{display_nome} reiniciou o Modo Treino. A página será recarregada.")
        return

    mensagem_global = ""
    if nome_jogador not in game_state.PEDIDOS_REINICIO:
        game_state.PEDIDOS_REINICIO.add(nome_jogador)
        mensagem_global = f"{display_nome} pediu para REINICIAR O JOGO. ({len(game_state.PEDIDOS_REINICIO)}/4)" 
        socketio.emit('mensagem_servidor', mensagem_global, room=room.room_id)

    jogadores_sentados = sum(1 for p in room.players.values() if p['slot'])
    
    if len(game_state.PEDIDOS_REINICIO) == 4 and jogadores_sentados == 4:
        mensagem_global = "Todos concordaram. Reiniciando o Jogo..."
        socketio.emit('mensagem_servidor', mensagem_global, room=room.room_id)
        socketio.sleep(3) 
        
        reset_room_state(room.room_id, "Jogo resetado. A página será recarregada para voltar ao lobby.")
    else:
        enviar_estado_para_sala(room.room_id, mensagem_global)

@socketio.on('ajustar_placar')
def handle_ajuste_placar(data):
    room, game_state, nome_jogador = get_game_context(request.sid)
    if not room: return

    display_nome = game_state.DISPLAY_NAMES.get(nome_jogador, nome_jogador) 
    time = data.get('time')
    mudanca = data.get('mudanca')
    
    if time not in game_state.PLACAR or mudanca not in [1, -1]:
        return
        
    pontos_ajustados = mudanca * PONTOS_AJUSTE_PLACAR
    game_state.PLACAR[time] += pontos_ajustados
    
    if game_state.PLACAR[time] < 0:
        game_state.PLACAR[time] = 0
        
    mensagem = f"{display_nome} ajustou o placar. Time {time}: {pontos_ajustados:+} pontos." 
    enviar_estado_para_sala(room.room_id, mensagem)

@socketio.on('pedir_undo')
def handle_pedir_undo(data):
    room, game_state, nome_jogador = get_game_context(request.sid)
    if not room: return

    if game_state.JOGADORES_BOTS:
        # Modo Bot (Undo/Redo) é tratado por 'voltar_jogada'
        # Esta é a lógica antiga de anular jogada
        if not game_state.ESTADO_ANTERIOR:
             enviar_estado_para_sala(room.room_id, "Não há jogada para anular.")
        else:
            game_state.MAOS = game_state.ESTADO_ANTERIOR['MAOS']
            game_state.TABULEIRO_GLOBAL = game_state.ESTADO_ANTERIOR['TABULEIRO_GLOBAL']
            game_state.PLACAR = game_state.ESTADO_ANTERIOR['PLACAR']
            game_state.JOGADOR_ATUAL_IDX = game_state.ESTADO_ANTERIOR['JOGADOR_ATUAL_IDX']
            game_state.PASSES_CONSECUTIVOS = game_state.ESTADO_ANTERIOR['PASSES_CONSECUTIVOS']
            game_state.GALO_CHALLENGE = game_state.ESTADO_ANTERIOR['GALO_CHALLENGE']
            game_state.PEDIDOS_FECHADO = game_state.ESTADO_ANTERIOR['PEDIDOS_FECHADO']
            game_state.DISPLAY_NAMES = game_state.ESTADO_ANTERIOR['DISPLAY_NAMES'] 
            game_state.DISPLAY_TEAM_NAMES = game_state.ESTADO_ANTERIOR['DISPLAY_TEAM_NAMES'] 
            
            game_state.ESTADO_ANTERIOR = {} 
            mensagem = "Última jogada (sua ou do bot) foi desfeita."
            enviar_estado_para_sala(room.room_id, mensagem)
        return

    # Lógica de votação normal para multiplayer
    display_nome = game_state.DISPLAY_NAMES.get(nome_jogador, nome_jogador) 
    ativo = data.get('ativo', False)
    if ativo:
        game_state.PEDIDOS_UNDO.add(nome_jogador)
    else:
        game_state.PEDIDOS_UNDO.discard(nome_jogador)
    
    mensagem = f"{display_nome} {'votou para ANULAR' if ativo else 'cancelou o voto de anulação'}. ({len(game_state.PEDIDOS_UNDO)}/4)" 

    if len(game_state.PEDIDOS_UNDO) == 4:
        if not game_state.ESTADO_ANTERIOR:
            mensagem = "Votação falhou: Nenhuma jogada para anular."
            game_state.PEDIDOS_UNDO = set()
            enviar_estado_para_sala(room.room_id, mensagem)
        else:
            # Restaurar estado...
            game_state.MAOS = game_state.ESTADO_ANTERIOR['MAOS']
            game_state.TABULEIRO_GLOBAL = game_state.ESTADO_ANTERIOR['TABULEIRO_GLOBAL']
            game_state.PLACAR = game_state.ESTADO_ANTERIOR['PLACAR']
            game_state.JOGADOR_ATUAL_IDX = game_state.ESTADO_ANTERIOR['JOGADOR_ATUAL_IDX']
            game_state.PASSES_CONSECUTIVOS = game_state.ESTADO_ANTERIOR['PASSES_CONSECUTIVOS']
            game_state.GALO_CHALLENGE = game_state.ESTADO_ANTERIOR['GALO_CHALLENGE']
            game_state.PEDIDOS_FECHADO = game_state.ESTADO_ANTERIOR['PEDIDOS_FECHADO']
            game_state.DISPLAY_NAMES = game_state.ESTADO_ANTERIOR['DISPLAY_NAMES'] 
            game_state.DISPLAY_TEAM_NAMES = game_state.ESTADO_ANTERIOR['DISPLAY_TEAM_NAMES']
            
            game_state.PEDIDOS_UNDO = set()
            game_state.ESTADO_ANTERIOR = {} 
            
            mensagem = "Votação aprovada! A última jogada foi desfeita."
            enviar_estado_para_sala(room.room_id, mensagem)
            checar_e_jogar_bot(room.room_id) 
    else:
        enviar_estado_para_sala(room.room_id, mensagem)

@socketio.on('pedir_fechado')
def handle_pedir_fechado(data):
    room, game_state, nome_jogador = get_game_context(request.sid)
    if not room: return

    if game_state.JOGADORES_BOTS:
        pass # Bot/Host pode forçar
    else:
        display_nome = game_state.DISPLAY_NAMES.get(nome_jogador, nome_jogador) 
        ativo = data.get('ativo', False)
        if ativo:
            game_state.PEDIDOS_FECHADO.add(nome_jogador)
        else:
            game_state.PEDIDOS_FECHADO.discard(nome_jogador)

        mensagem = f"{display_nome} {'votou por JOGO FECHADO' if ativo else 'cancelou o voto'}. ({len(game_state.PEDIDOS_FECHADO)}/4)" 

        jogadores_sentados = sum(1 for p in room.players.values() if p['slot'])
        if len(game_state.PEDIDOS_FECHADO) != 4 or jogadores_sentados != 4:
             enviar_estado_para_sala(room.room_id, mensagem)
             return
    
    pontos_time_a = 0
    pontos_time_b = 0
    
    for nome in game_state.JOGADORES_NA_ORDEM:
        if nome in game_state.MAOS:
            if time_do_jogador(nome) == 'A':
                pontos_time_a += somar_pecas_mao(game_state.MAOS[nome])
            else:
                pontos_time_b += somar_pecas_mao(game_state.MAOS[nome])

    pontos_a_arredondado = arredondar_para_menor_multiplo_de_5(pontos_time_a)
    pontos_b_arredondado = arredondar_para_menor_multiplo_de_5(pontos_time_b)

    if pontos_time_a < pontos_time_b:
        if game_state.PONTUACAO_AUTOMATICA: 
            game_state.PLACAR['A'] += pontos_b_arredondado
            log_data = { 'nome': "Time A (Jogo Fechado)", 'pontos': pontos_b_arredondado }
            socketio.emit('nova_pontuacao_log', log_data, room=room.room_id)
            game_state.LOG_PONTOS_ATUAL.append(log_data)
        mensagem = f"JOGO FECHADO! Time A ({pontos_time_a} pips) vence Time B ({pontos_time_b} pips). Time A ganha {pontos_b_arredondado} pontos."
    elif pontos_time_b < pontos_time_a:
        if game_state.PONTUACAO_AUTOMATICA: 
            game_state.PLACAR['B'] += pontos_a_arredondado
            log_data = { 'nome': "Time B (Jogo Fechado)", 'pontos': pontos_a_arredondado }
            socketio.emit('nova_pontuacao_log', log_data, room=room.room_id)
            game_state.LOG_PONTOS_ATUAL.append(log_data)
        mensagem = f"JGO FECHADO! Time B ({pontos_time_b} pips) vence Time A ({pontos_time_a} pips). Time B ganha {pontos_a_arredondado} pontos."
    else:
        mensagem = f"JOGO FECHADO! Empate em pips ({pontos_time_a}). Ninguém marca pontos."

    game_state.ULTIMO_BATEDOR = None 
    
    enviar_estado_para_sala(room.room_id, mensagem)
    socketio.sleep(5)
    iniciar_nova_rodada(room.room_id) 

@socketio.on('toggle_auto_score')
def handle_toggle_auto_score():
    room, game_state, nome_jogador = get_game_context(request.sid)
    if not room: return
        
    game_state.PONTUACAO_AUTOMATICA = not game_state.PONTUACAO_AUTOMATICA
    display_nome = game_state.DISPLAY_NAMES.get(nome_jogador, nome_jogador)
    
    socketio.emit('atualizar_auto_score', game_state.PONTUACAO_AUTOMATICA, room=room.room_id)
    enviar_estado_para_sala(room.room_id, f"{display_nome} {'ATIVOU' if game_state.PONTUACAO_AUTOMATICA else 'DESATIVOU'} a pontuação automática.")

@socketio.on('voltar_jogada')
def handle_voltar_jogada():
    room, game_state, nome_jogador = get_game_context(request.sid)
    if not room: return
    
    if not game_state.JOGADORES_BOTS or not game_state.HISTORICO_ESTADOS:
        return 

    estado_atual = capturar_estado_atual(game_state)
    game_state.PILHA_REDO.append(estado_atual)
    game_state.HISTORICO_ESTADOS.pop() 
    
    if not game_state.HISTORICO_ESTADOS:
        game_state.PILHA_REDO.pop() 
        return
        
    estado_anterior = game_state.HISTORICO_ESTADOS[-1] 
    restaurar_estado_completo(game_state, estado_anterior)
    
    enviar_estado_para_sala(room.room_id, "Jogada desfeita.")
    socketio.emit('reconstruir_log_pontos', game_state.LOG_PONTOS_ATUAL, room=room.room_id)

@socketio.on('avancar_jogada')
def handle_avancar_jogada():
    room, game_state, nome_jogador = get_game_context(request.sid)
    if not room: return

    if not game_state.JOGADORES_BOTS or not game_state.PILHA_REDO:
        return 

    estado_futuro = game_state.PILHA_REDO.pop()
    game_state.HISTORICO_ESTADOS.append(estado_futuro)
    restaurar_estado_completo(game_state, estado_futuro)
    
    enviar_estado_para_sala(room.room_id, "Jogada refeita.")
    socketio.emit('reconstruir_log_pontos', game_state.LOG_PONTOS_ATUAL, room=room.room_id)

# ---------------------------
# Iniciar Servidor
# ---------------------------
if __name__ == '__main__':
    """Roda o servidor localmente para testes (sem Gunicorn)."""
    # Importação do eventlet é necessária para a compatibilidade total com SocketIO
    import eventlet
    # Aplica o patch no sistema operacional
    eventlet.monkey_patch()
    
    print("Iniciando servidor Flask (com Múltiplas Salas) em http://127.0.0.1:5000")
    # Usa o eventlet/socketio para rodar o app localmente
    socketio.run(app, host='0.0.0.0', port=5000, debug=True, allow_unsafe_werkzeug=True)
# Se não for __main__ (ou seja, se for o Gunicorn), ele não executa esta parte.
