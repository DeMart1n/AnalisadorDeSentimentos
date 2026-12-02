from django.test import TestCase
from django.contrib.auth.hashers import make_password

from .importacao import ErroDeImportacao, importar
from .models import USUARIO, Conversa, Mensagem, Users
from .auth import token_generator

CSV = (
    "conversa_id,ordem,autor,texto,timestamp,rotulo\n"
    "c1,2,usuario,demorou demais,2026-01-02T10:01:00,negativo\n"
    "c1,1,sistema,voce esta na fila,2026-01-02T10:00:00,\n"
    "c2,1,usuario,obrigado resolveu,,positivo\n"
)


class ImportacaoTest(TestCase):
    def test_importa_e_ordena_por_conversa(self):
        conversas, mensagens = importar(CSV, fonte="teste")
        self.assertEqual((conversas, mensagens), (2, 3))
        textos = list(Conversa.objects.get(origem_id="c1").mensagens.values_list("ordem", "autor"))
        self.assertEqual(textos, [(1, "sistema"), (2, "usuario")])
        self.assertEqual(Mensagem.objects.get(ordem=2, conversa__origem_id="c1").rotulo_real, "negativo")

    def test_reimportar_substitui_sem_duplicar(self):
        importar(CSV, fonte="teste")
        importar(CSV, fonte="teste")
        self.assertEqual(Conversa.objects.count(), 2)
        self.assertEqual(Mensagem.objects.count(), 3)

    def test_arquivo_invalido_nao_grava_nada(self):
        ruim = CSV + "c3,1,robo,oi,,\n"
        with self.assertRaises(ErroDeImportacao):
            importar(ruim, fonte="teste")
        self.assertEqual(Conversa.objects.count(), 0)

    def test_ordem_repetida_na_mesma_conversa(self):
        with self.assertRaises(ErroDeImportacao):
            importar("conversa_id,ordem,autor,texto\nc1,1,usuario,a\nc1,1,usuario,b\n", fonte="teste")

    def test_json(self):
        dados = '[{"conversa_id":"c9","ordem":1,"autor":"usuario","texto":"oi"}]'
        self.assertEqual(importar(dados, fonte="teste", formato="json"), (1, 1))

    def test_delimitador_ponto_e_virgula(self):
        csv_ponto_virgula = (
            "conversa_id;ordem;autor;texto\n"
            "c10;1;usuario;tudo bem\n"
            "c10;2;atendente;ola como posso ajudar\n"
        )
        conversas, mensagens = importar(csv_ponto_virgula, fonte="teste_pv")
        self.assertEqual((conversas, mensagens), (1, 2))
        self.assertEqual(Mensagem.objects.filter(conversa__origem_id="c10").count(), 2)

    def test_arquivo_com_utf8_bom(self):
        csv_bom = "\ufeffconversa_id,ordem,autor,texto\nc11,1,usuario,ola com bom\n"
        conversas, mensagens = importar(csv_bom, fonte="teste_bom")
        self.assertEqual((conversas, mensagens), (1, 1))
        self.assertTrue(Conversa.objects.filter(origem_id="c11").exists())

    def test_aliases_colunas_e_papeis_corporativo(self):
        # CSV com aliases: conversa, seq, origem, autor, mensagem, contato, telefone
        csv_corp = (
            "conversa,seq,origem,autor,mensagem,contato,telefone\n"
            "chat_100,1,cliente,Mariana Souza,Gostaria de saber meu saldo,Mariana Souza,11999998888\n"
            "chat_100,2,atendimento,Carlos Agente,Ola Mariana o seu saldo e 100 reais,Mariana Souza,11999998888\n"
            "chat_100,3,sistema,URA Bot,Protocolo finalizado,Mariana Souza,11999998888\n"
        )
        conversas, mensagens = importar(csv_corp, fonte="blip_corp")
        self.assertEqual((conversas, mensagens), (1, 3))
        msgs = list(Conversa.objects.get(origem_id="chat_100").mensagens.values_list("ordem", "autor", "texto"))
        self.assertEqual(msgs[0], (1, "usuario", "Gostaria de saber meu saldo"))
        self.assertEqual(msgs[1], (2, "atendente", "Ola [NOME] o seu saldo e 100 reais"))
        self.assertEqual(msgs[2], (3, "sistema", "Protocolo finalizado"))

    def test_nome_com_ura_ou_bot_nao_vira_sistema(self):
        csv_nomes = (
            "conversa,seq,origem,autor,mensagem\n"
            "chat_200,1,cliente,Thiago Moura,Estou esperando faz tempo\n"
            "chat_200,2,atendente,Laura Botelho,Vou verificar\n"
            "chat_200,3,,Chatbot Loja,Atendimento encerrado\n"
        )
        importar(csv_nomes, fonte="nomes")
        autores = list(Conversa.objects.get(origem_id="chat_200").mensagens.values_list("autor", flat=True))
        self.assertEqual(autores, ["usuario", "atendente", "sistema"])

    def test_fallback_ordenacao_sem_coluna_ordem(self):
        # Sem coluna de ordem/seq: ordenação automática pela linha ou timestamp
        csv_sem_ordem = (
            "ticket_id,sender,body,data_hora\n"
            "tk_1,user,segunda msg,2026-03-01T10:05:00\n"
            "tk_1,user,primeira msg,2026-03-01T10:00:00\n"
        )
        conversas, mensagens = importar(csv_sem_ordem, fonte="zendesk")
        self.assertEqual((conversas, mensagens), (1, 2))
        msgs = list(Conversa.objects.get(origem_id="tk_1").mensagens.order_by("ordem").values_list("ordem", "texto"))
        self.assertEqual(msgs, [(1, "primeira msg"), (2, "segunda msg")])

    def test_importacao_persiste_dados_anonimizados(self):
        csv_sensivel = (
            "conversa,origem,autor,contato,telefone,mensagem\n"
            "c_lgpd,cliente,Lucas Mendes Cod 1234,Lucas Mendes,11988887777,Ola sou o Lucas meu cpf e 111.444.777-35 e email lucas@empresa.com\n"
            "c_lgpd,atendimento,Mariana Suporte,Lucas Mendes,11988887777,Ola Lucas ligaremos no 11988887777\n"
        )
        conversas, mensagens = importar(csv_sensivel, fonte="lgpd_teste")
        self.assertEqual((conversas, mensagens), (1, 2))

        conversa = Conversa.objects.get(origem_id="c_lgpd")
        msg1 = conversa.mensagens.get(ordem=1)
        msg2 = conversa.mensagens.get(ordem=2)

        # Dados sensíveis não devem existir em texto puro no banco de dados
        self.assertNotIn("111.444.777-35", msg1.texto)
        self.assertNotIn("lucas@empresa.com", msg1.texto)
        self.assertNotIn("Lucas", msg1.texto)
        self.assertNotIn("11988887777", msg2.texto)

        self.assertIn("[CPF]", msg1.texto)
        self.assertIn("[EMAIL]", msg1.texto)
        self.assertIn("[NOME]", msg1.texto)
        self.assertIn("[TELEFONE]", msg2.texto)


from .anonimizador import (
    anonimizar_cartao,
    anonimizar_cnpj,
    anonimizar_cpf,
    anonimizar_email,
    anonimizar_nomes,
    anonimizar_telefone,
    anonimizar_texto,
    extrair_nomes_do_dialogo,
    validar_cpf_checksum,
)


class AnonimizadorTest(TestCase):
    def test_anonimizar_email(self):
        texto = "contato via user.teste@provedor.com.br ou admin@empresa.org"
        self.assertEqual(anonimizar_email(texto), "contato via [EMAIL] ou [EMAIL]")

    def test_anonimizar_cpf_formatado_e_nao_formatado(self):
        # CPF formatado e numérico com checksum válido (111.444.777-35)
        texto = "CPF formatado 111.444.777-35 e sem mascara 11144477735"
        self.assertEqual(anonimizar_cpf(texto), "CPF formatado [CPF] e sem mascara [CPF]")

    def test_nao_anonimiza_numero_de_pedido_como_cpf(self):
        # 11 dígitos que NÃO possuem checksum de CPF não devem ser mascarados como CPF
        pedido = "meu pedido e 10023456789"
        self.assertFalse(validar_cpf_checksum("10023456789"))
        self.assertEqual(anonimizar_cpf(pedido), "meu pedido e 10023456789")

    def test_anonimizar_cnpj_formatado_e_numerico(self):
        texto = "CNPJ 11.222.333/0001-81 ou 11222333000181 da filial"
        self.assertEqual(anonimizar_cnpj(texto), "CNPJ [CNPJ] ou [CNPJ] da filial")

    def test_anonimizar_cartao_credito_com_luhn(self):
        # Cartão de 16 dígitos com Luhn válido
        texto = "paguei com o cartao 4532 0151 1283 0366 confirmado"
        self.assertEqual(anonimizar_cartao(texto), "paguei com o cartao [CARTAO] confirmado")

    def test_anonimizar_telefones_diversos(self):
        casos = [
            ("meu tel e (11) 98765-4321", "meu tel e [TELEFONE]"),
            ("ligue para 11987654321 urgente", "ligue para [TELEFONE] urgente"),
            ("fixo de sp (11) 3214-5678", "fixo de sp [TELEFONE]"),
            ("com ddi +55 11 98765-4321", "com ddi [TELEFONE]"),
        ]
        for entrada, esperado in casos:
            with self.subTest(entrada=entrada):
                self.assertEqual(anonimizar_telefone(entrada), esperado)

    def test_anonimizar_nomes_sem_falsos_positivos(self):
        # "Ana" não pode mascarar "semana" ou "banana"
        nomes = {"Ana", "Lucas Mendes Cod 1234"}
        texto = "Nesta semana o Lucas Mendes falou com a Ana sobre a banana"
        resultado = anonimizar_nomes(texto, nomes_conhecidos=nomes)
        self.assertIn("Nesta semana", resultado)
        self.assertIn("banana", resultado)
        self.assertNotIn("Lucas Mendes", resultado)
        self.assertNotIn("Ana sobre", resultado)
        self.assertIn("[NOME]", resultado)

    def test_precedencia_pipeline_completo(self):
        texto = (
            "Ola me chamo Lucas Mendes meu email e lucas11999998888@gmail.com, "
            "meu cpf e 111.444.777-35 e telefone (11) 98888-7777"
        )
        res = anonimizar_texto(texto, nomes_conhecidos={"Lucas Mendes"})
        self.assertNotIn("Lucas Mendes", res)
        self.assertNotIn("lucas11999998888@gmail.com", res)
        self.assertNotIn("111.444.777-35", res)
        self.assertNotIn("98888-7777", res)
        self.assertIn("[EMAIL]", res)
        self.assertIn("[CPF]", res)
        self.assertIn("[TELEFONE]", res)
        self.assertIn("[NOME]", res)

    def test_extrair_nomes_do_dialogo(self):
        msgs = [
            {"autor": "usuario", "texto": "oi"},
            {"autor": "sistema", "texto": "Bem vindo! Informe seu nome por favor:"},
            {"autor": "usuario", "texto": "vinicius"},
            {"autor": "sistema", "texto": "Obrigado *vinicius* digite o setor:"},
            {"autor": "atendente", "texto": "Olá! vinicius Sou João Augusto e vou te acompanhar"},
        ]
        nomes = extrair_nomes_do_dialogo(msgs)
        self.assertIn("vinicius", nomes)
        self.assertIn("João Augusto", nomes)

    def test_importacao_anonimiza_nomes_organicos_do_dialogo(self):
        csv_dialogo = (
            "conversa,ordem,origem,mensagem\n"
            "chat_vini,1,usuario,oi\n"
            "chat_vini,2,sistema,Bem vindo! Informe seu nome por favor: 0 para sair\n"
            "chat_vini,3,usuario,vinicius\n"
            "chat_vini,4,sistema,Obrigado *vinicius* digite a opcao:\n"
            "chat_vini,5,atendimento,Ola vinicius Sou Carlos Augusto e vou te acompanhar\n"
        )
        importar(csv_dialogo, fonte="teste_vini")
        conv = Conversa.objects.get(origem_id="chat_vini")
        msgs = {m.ordem: m.texto for m in conv.mensagens.all()}

        self.assertEqual(msgs[3], "[NOME]")
        self.assertIn("*[NOME]*", msgs[4])
        self.assertNotIn("vinicius", msgs[3])
        self.assertNotIn("vinicius", msgs[4])
        self.assertNotIn("vinicius", msgs[5])
        self.assertNotIn("Carlos", msgs[5])
        self.assertNotIn("Augusto", msgs[5])

    def test_anonimizar_cartao_contato_whatsapp(self):
        csv_card = (
            'conversa,ordem,origem,mensagem\n'
            'chat_card,1,usuario,"**Contact:** *Name:* Flavinha *Number (1):* 11988887777"\n'
            'chat_card,2,atendimento,"Certo, vou chamar a Flavinha agora"\n'
        )
        importar(csv_card, fonte="teste_card")
        conv = Conversa.objects.get(origem_id="chat_card")
        msgs = {m.ordem: m.texto for m in conv.mensagens.all()}

        self.assertNotIn("Flavinha", msgs[1])
        self.assertNotIn("Flavinha", msgs[2])
        self.assertNotIn("11988887777", msgs[1])
        self.assertIn("[NOME]", msgs[1])
        self.assertIn("[TELEFONE]", msgs[1])
        self.assertIn("[NOME]", msgs[2])


from .avaliacao import avaliar, dividir_por_conversa, mcnemar, split_congelado
from .modelos import carregar
from .models import NEGATIVO, NEUTRO, POSITIVO


class LexicoTest(TestCase):
    def setUp(self):
        self.modelo = carregar("lexico")

    def test_polaridade(self):
        rotulos, _ = self.modelo.prever(["atendimento excelente", "péssimo, muita demora", "meu pedido é 4512"])
        self.assertEqual(rotulos, [POSITIVO, NEGATIVO, NEUTRO])

    def test_negacao_inverte(self):
        rotulos, _ = self.modelo.prever(["não gostei do atendimento"])
        self.assertEqual(rotulos, [NEGATIVO])


class AvaliacaoTest(TestCase):
    def _dados(self):
        # 10 conversas, 2 mensagens cada
        return [(c, f"texto {c}-{i}", POSITIVO if i == 0 else NEGATIVO) for c in range(10) for i in range(2)]

    def test_split_nao_vaza_conversa_entre_treino_e_teste(self):
        treino, teste = dividir_por_conversa(self._dados())
        self.assertFalse({d[0] for d in treino} & {d[0] for d in teste})
        self.assertEqual(len(treino) + len(teste), 20)

    def test_split_e_deterministico(self):
        self.assertEqual(dividir_por_conversa(self._dados()), dividir_por_conversa(self._dados()))

    def test_avaliar_devolve_f1_e_matriz(self):
        treino, teste = dividir_por_conversa(self._dados())
        r = avaliar(carregar("lexico"), treino, teste)
        self.assertIn("f1_macro", r)
        self.assertEqual(len(r["matriz"]), 3)
        self.assertEqual(len(r["y_pred"]), len(teste))

    def test_split_congelado_nao_muda_com_conversa_nova(self):
        import tempfile
        from pathlib import Path

        from .avaliacao import carregar_dados
        from .models import USUARIO, Conversa, Mensagem

        def nova(origem):
            c = Conversa.objects.create(fonte="t", origem_id=origem)
            Mensagem.objects.create(conversa=c, ordem=0, autor=USUARIO, texto=origem, rotulo_real=POSITIVO)

        for i in range(10):
            nova(str(i))
        with tempfile.TemporaryDirectory() as d:
            arquivo = Path(d) / "split.json"
            _, teste_antes = split_congelado(carregar_dados(), arquivo)
            for i in range(10, 30):
                nova(str(i))
            treino, teste = split_congelado(carregar_dados(), arquivo)
        self.assertEqual(teste, teste_antes)
        self.assertEqual(len(treino) + len(teste), 30)

    def test_mcnemar_exige_mesmo_conjunto_de_teste(self):
        a = {"y_true": [POSITIVO], "y_pred": [POSITIVO]}
        b = {"y_true": [NEGATIVO], "y_pred": [NEGATIVO]}
        with self.assertRaises(ValueError):
            mcnemar(a, b)

    def test_mcnemar_detecta_modelo_melhor(self):
        y = [POSITIVO] * 30
        bom = {"y_true": y, "y_pred": y}
        ruim = {"y_true": y, "y_pred": [NEGATIVO] * 30}
        self.assertTrue(mcnemar(bom, ruim)["significativo"])

    def test_mcnemar_modelos_iguais_nao_e_significativo(self):
        y = [POSITIVO] * 30
        igual = {"y_true": y, "y_pred": y}
        self.assertFalse(mcnemar(igual, dict(igual))["significativo"])


class EscadaTest(TestCase):
    def test_registro_tem_os_tres_degraus(self):
        from .modelos import REGISTRO

        self.assertEqual(set(REGISTRO), {"lexico", "classico", "bertimbau"})

    def test_carregar_modelo_desconhecido(self):
        with self.assertRaises(ValueError):
            carregar("gpt")

    def test_todos_expoem_a_mesma_interface(self):
        # bertimbau fica de fora se torch não estiver instalado no ambiente leve
        classes = [type(carregar("lexico")), type(carregar("classico"))]
        try:
            from .modelos.bertimbau import Bertimbau
            classes.append(Bertimbau)
        except ImportError:
            pass

        for classe in classes:
            self.assertTrue(callable(getattr(classe, "treinar")))
            self.assertTrue(callable(getattr(classe, "prever")))
            self.assertTrue(hasattr(classe, "nome"))

    def test_config_sem_pesos_nao_conta_como_treinado(self):
        import tempfile
        from pathlib import Path

        from .modelos.bertimbau import pesos_salvos

        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "config.json").write_text("{}")
            self.assertFalse(pesos_salvos(d))
            (d / "model.safetensors").write_bytes(b"")
            self.assertTrue(pesos_salvos(d))


from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile

from .indicadores import indicadores
from datetime import timedelta
from django.utils import timezone


class IndicadoresTest(TestCase):
    def test_trajetoria_negativa_para_positiva(self):
        i = indicadores([NEUTRO, NEGATIVO, NEGATIVO, POSITIVO])
        self.assertEqual(i["abertura"], NEUTRO)
        self.assertEqual(i["encerramento"], POSITIVO)
        self.assertEqual(i["delta"], 1)
        self.assertEqual(i["pior_momento"], 2)
        self.assertEqual(i["n_mensagens"], 4)

    def test_neutro_no_meio_nao_conta_como_troca(self):
        self.assertEqual(indicadores([NEGATIVO, NEUTRO, NEGATIVO])["trocas_de_polaridade"], 0)
        self.assertEqual(indicadores([NEGATIVO, NEUTRO, POSITIVO])["trocas_de_polaridade"], 1)

    def test_sem_rotulo_devolve_none(self):
        self.assertIsNone(indicadores([]))
        self.assertIsNone(indicadores([None, None]))


class ApiTest(TestCase):
    def setUp(self):
        importar(CSV, fonte="teste")
        self.admin = Users.objects.create(
            name="Admin",
            email="admin@email.com",
            password=make_password("senha123"),
            role="ADMIN",
        )
        self.admin_token, _ = token_generator(self.admin)
        self.admin_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.admin_token}"}

        self.user = Users.objects.create(
            name="User",
            email="user@email.com",
            password=make_password("senha123"),
            role="USER",
        )
        self.user_token, _ = token_generator(self.user)
        self.user_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.user_token}"}

    def _falso_modelo(self, textos):
        return [NEUTRO] * len(textos), [0.9] * len(textos)

    def test_upload_sem_token_bloqueia_401(self):
        arquivo = SimpleUploadedFile("novo.csv", CSV.encode(), content_type="text/csv")
        r = self.client.post("/api/upload", {"arquivo": arquivo, "fonte": "via-api"})
        self.assertEqual(r.status_code, 401)

    def test_upload_com_role_user_bloqueia_403(self):
        arquivo = SimpleUploadedFile("novo.csv", CSV.encode(), content_type="text/csv")
        r = self.client.post("/api/upload", {"arquivo": arquivo, "fonte": "via-api"}, **self.user_headers)
        self.assertEqual(r.status_code, 403)

    def test_upload_com_role_admin_sucesso_201(self):
        arquivo = SimpleUploadedFile("novo.csv", CSV.encode(), content_type="text/csv")
        r = self.client.post("/api/upload", {"arquivo": arquivo, "fonte": "via-api"}, **self.admin_headers)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["conversas"], 2)
        self.assertEqual(r.json()["mensagens"], 3)
        self.assertEqual(r.json()["status"], "importado")

    def test_analisar_sem_token_bloqueia_401(self):
        r = self.client.post(
            "/api/conversas/analisar",
            {"fonte": "teste", "modelo": "lexico"},
            content_type="application/json",
        )
        self.assertEqual(r.status_code, 401)

    def test_analisar_conversas_com_token_sucesso(self):
        with patch("analise.classificador.modelo") as m:
            m.return_value.prever.side_effect = self._falso_modelo
            r = self.client.post(
                "/api/conversas/analisar",
                {"fonte": "teste", "modelo": "lexico"},
                content_type="application/json",
                **self.user_headers,
            )
        self.assertEqual(r.status_code, 202)
        self.assertEqual(r.json()["fonte"], "teste")
        self.assertEqual(r.json()["total_conversas"], 2)
        status = self.client.get(f"/api/conversas/analisar/{r.json()['tarefa_id']}", **self.user_headers)
        self.assertEqual(status.json()["mensagens_classificadas"], 2)

    def test_analisar_conversas_fonte_inexistente(self):
        r = self.client.post(
            "/api/conversas/analisar",
            {"fonte": "inexistente"},
            content_type="application/json",
            **self.user_headers,
        )
        self.assertEqual(r.status_code, 404)

    def test_analisar_conversas_modelo_invalido(self):
        r = self.client.post(
            "/api/conversas/analisar",
            {"fonte": "teste", "modelo": "modelo_invalido"},
            content_type="application/json",
            **self.user_headers,
        )
        self.assertEqual(r.status_code, 400)

    def test_register_e_login(self):
        r_reg = self.client.post(
            "/api/register",
            {"name": "Teste", "email": "teste@email.com", "password": "senha_segura"},
            content_type="application/json",
        )
        self.assertEqual(r_reg.status_code, 201)
        self.assertEqual(r_reg.json()["name"], "Teste")
        self.assertNotIn("password", r_reg.json())

        r_login = self.client.post(
            "/api/login",
            {"email": "teste@email.com", "password": "senha_segura"},
            content_type="application/json",
        )
        self.assertEqual(r_login.status_code, 200)
        self.assertIn("access_token", r_login.json())
        self.assertIn("refresh_token", r_login.json())

    def test_refresh_token_sucesso(self):
        r_login = self.client.post(
            "/api/login",
            {"email": "user@email.com", "password": "senha123"},
            content_type="application/json",
        )
        self.assertEqual(r_login.status_code, 200)
        refresh_token = r_login.json()["refresh_token"]

        r_refresh = self.client.post(
            "/api/refresh",
            {"refresh_token": refresh_token},
            content_type="application/json",
        )
        self.assertEqual(r_refresh.status_code, 200)
        self.assertIn("access_token", r_refresh.json())
        self.assertIn("refresh_token", r_refresh.json())
        self.assertTrue(r_refresh.json()["access_token"])

    def test_refresh_token_invalido(self):
        r = self.client.post(
            "/api/refresh",
            {"refresh_token": "token_completamente_invalido.123"},
            content_type="application/json",
        )
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["erro"], "Refresh token inválido.")

    def test_refresh_rejeita_access_token(self):
        r_login = self.client.post(
            "/api/login",
            {"email": "user@email.com", "password": "senha123"},
            content_type="application/json",
        )
        self.assertEqual(r_login.status_code, 200)
        access_token = r_login.json()["access_token"]

        r = self.client.post(
            "/api/refresh",
            {"refresh_token": access_token},
            content_type="application/json",
        )
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["erro"], "Token inválido para esta operação.")

    def test_refresh_payload_vazio(self):
        r = self.client.post(
            "/api/refresh",
            {},
            content_type="application/json",
        )
        self.assertEqual(r.status_code, 400)

    def test_upload_recusa_arquivo_invalido_sem_gravar(self):
        ruim = SimpleUploadedFile("ruim.csv", b"conversa_id,ordem\nc1,x\n", content_type="text/csv")
        r = self.client.post("/api/upload", {"arquivo": ruim, "fonte": "ruim"}, **self.admin_headers)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Conversa.objects.filter(fonte="ruim").exists())

    def test_upload_sem_arquivo(self):
        self.assertEqual(self.client.post("/api/upload", **self.admin_headers).status_code, 400)

    def test_lista_conversas(self):
        r = self.client.get("/api/conversas")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["total"], 2)

    def test_detalhe_da_conversa(self):
        conversa = Conversa.objects.get(origem_id="c1")
        r = self.client.get(f"/api/conversas/{conversa.id}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["mensagens"]), 2)

    def test_conversa_inexistente(self):
        self.assertEqual(self.client.get("/api/conversas/99999").status_code, 404)

    def test_metricas(self):
        Mensagem.objects.filter(autor=USUARIO).update(emocoes_pred=[])
        Mensagem.objects.filter(autor=USUARIO).filter(pk=Mensagem.objects.filter(autor=USUARIO).first().pk) \
            .update(emocoes_pred=["raiva", "tristeza"])
        r = self.client.get("/api/metricas")
        self.assertEqual(r.status_code, 200)
        self.assertIn("distribuicao", r.json())
        emocoes = r.json()["emocoes"]["contagem"]
        self.assertEqual(r.json()["emocoes"]["mensagens"], Mensagem.objects.filter(autor=USUARIO).count())
        self.assertEqual((emocoes["raiva"], emocoes["tristeza"], emocoes["alegria"]), (1, 1, 0))
        self.assertEqual(emocoes["neutro"], Mensagem.objects.filter(autor=USUARIO).count() - 1)

    def test_fontes(self):
        importar(CSV.replace("c1", "d1").replace("c2", "d2"), fonte="outra")
        Mensagem.objects.filter(conversa__fonte="teste", autor=USUARIO).update(rotulo_pred="neutro")
        fontes = {f["fonte"]: f for f in self.client.get("/api/fontes").json()["fontes"]}
        self.assertEqual(set(fontes), {"teste", "outra"})
        t = fontes["teste"]
        self.assertEqual((t["conversas"], t["total_mensagens"], t["mensagens_cliente"], t["classificadas"]), (2, 3, 2, 2))
        self.assertEqual(fontes["outra"]["classificadas"], 0)
        # a importação mais recente vem primeiro (data forçada para não depender da ordem alfabética)
        Conversa.objects.filter(fonte="teste").update(criada_em=timezone.now() + timedelta(days=1))
        ordem = [f["fonte"] for f in self.client.get("/api/fontes").json()["fontes"]]
        self.assertEqual(ordem, ["teste", "outra"])

    def test_listar_conversas_filtra_por_fonte(self):
        # a tela de importação mostra só as conversas do arquivo recém-importado
        importar(CSV.replace("c1", "d1").replace("c2", "d2"), fonte="outra")
        r = self.client.get("/api/conversas", {"fonte": "outra"}).json()
        self.assertEqual(r["total"], 2)
        self.assertEqual({c["fonte"] for c in r["conversas"]}, {"outra"})

    def test_openapi_spec(self):
        r = self.client.get("/api/openapi.yaml")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/yaml", r.headers.get("Content-Type", ""))
        self.assertIn("openapi: 3.1.0", r.content.decode("utf-8"))

    def test_cors_options_preflight(self):
        # Testa se a requisição OPTIONS para /api/upload retorna 200 com os cabeçalhos de CORS
        r = self.client.options("/api/upload")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("Access-Control-Allow-Origin"), "*")
        self.assertIn("POST", r.headers.get("Access-Control-Allow-Methods", ""))
        self.assertIn("Authorization", r.headers.get("Access-Control-Allow-Headers", ""))

    def test_docs(self):
        r = self.client.get("/api/docs")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/html", r.headers.get("Content-Type", ""))
        self.assertIn("@scalar/api-reference", r.content.decode("utf-8"))
        self.assertIn("/api/openapi.yaml", r.content.decode("utf-8"))


class RotuloEmocaoTest(TestCase):
    def test_reimportar_nao_apaga_anotacao_humana(self):
        from django.db.models import ProtectedError

        from .models import HUMANO, RotuloEmocao

        csv_ = "conversa_id,ordem,autor,texto\nc1,1,usuario,adorei esperar 40 min\n"
        importar(csv_, fonte="chat")
        m = Mensagem.objects.get()
        r = RotuloEmocao.objects.create(mensagem=m, origem=HUMANO, anotador="a1", raiva=True)
        self.assertEqual(r.emocoes, ["raiva"])
        with self.assertRaises(ProtectedError):
            importar(csv_, fonte="chat")
        self.assertTrue(RotuloEmocao.objects.exists())

    def test_importar_brighter_idempotente(self):
        import tempfile
        from pathlib import Path

        from django.core.management import call_command

        from .models import RotuloEmocao

        cab = "id,text,anger,disgust,fear,joy,sadness,surprise\n"
        with tempfile.TemporaryDirectory() as d:
            for s in ["train", "dev", "test"]:
                Path(d, f"{s}.csv").write_text(cab + f"ptbr_{s}_track_b_1,adorei esperar 40 min,2,0,0,0,1,0\n")
            call_command("importar_brighter", dir=Path(d), stdout=open("/dev/null", "w"))
            call_command("importar_brighter", dir=Path(d), stdout=open("/dev/null", "w"))
        self.assertEqual(RotuloEmocao.objects.count(), 3)
        r = RotuloEmocao.objects.first()
        self.assertEqual(r.emocoes, ["raiva", "tristeza"])
        self.assertEqual(r.intensidades["raiva"], 2)

    def test_ciclo_de_anotacao(self):
        import csv
        import io
        import tempfile
        from pathlib import Path

        from django.core.management import call_command
        from django.core.management.base import CommandError

        from .models import RotuloEmocao

        csv_ = ("conversa_id,ordem,autor,texto\n"
                "c1,1,atendente,posso ajudar?\nc1,2,usuario,adorei esperar 40 min\n"
                "c1,3,usuario,ok\nc2,1,usuario,qual o prazo?\n")
        importar(csv_, fonte="chat")
        with tempfile.TemporaryDirectory() as d:
            arq = Path(d) / "a.csv"
            call_command("anotacao", "exportar", str(arq), fontes=["chat"], n=10, stdout=io.StringIO())
            linhas = list(csv.DictReader(arq.open()))
            self.assertEqual(len(linhas), 3)  # só cliente
            primeira = next(l for l in linhas if l["texto"] == "adorei esperar 40 min")
            self.assertEqual(primeira["anterior"], "posso ajudar?")

            def anotar(nome, marca):
                for l in linhas:
                    l.update({"raiva": "1"} if l["texto"] == "adorei esperar 40 min" else {"neutro": marca})
                with arq.open("w") as f:
                    w = csv.DictWriter(f, fieldnames=linhas[0].keys())
                    w.writeheader()
                    w.writerows(linhas)
                call_command("anotacao", "importar", str(arq), anotador=nome, stdout=io.StringIO())

            anotar("a", "1")
            anotar("b", "")  # b deixou as neutras em branco: puladas
            self.assertEqual(RotuloEmocao.objects.filter(anotador="a").count(), 3)
            self.assertEqual(RotuloEmocao.objects.filter(anotador="b").count(), 1)
            out = io.StringIO()
            call_command("anotacao", "kappa", "a", "b", stdout=out)
            self.assertIn("1 mensagens em comum", out.getvalue())

            linhas[0].update({"neutro": "1", "raiva": "1"})
            with arq.open("w") as f:
                w = csv.DictWriter(f, fieldnames=linhas[0].keys())
                w.writeheader()
                w.writerows(linhas)
            with self.assertRaises(CommandError):
                call_command("anotacao", "importar", str(arq), anotador="c", stdout=io.StringIO())

    def test_importar_goemotions(self):
        import json
        import tempfile
        from pathlib import Path

        from django.core.management import call_command

        from .models import RotuloEmocao

        with tempfile.TemporaryDirectory() as d:
            arq = Path(d) / "t.jsonl"
            arq.write_text(json.dumps({"id": "e1", "split": "dev", "texto": "x", "ekman": ["anger", "fear"],
                                       "original": [], "texto_pt": "[NAME] me assustou, que raiva"}) + "\n")
            call_command("importar_goemotions", arquivo=arq, stdout=open("/dev/null", "w"))
        r = RotuloEmocao.objects.get()
        self.assertEqual(r.emocoes, ["raiva", "medo"])
        self.assertEqual(r.mensagem.conversa.origem_id, "dev_e1")
        self.assertTrue(r.mensagem.texto.startswith("[NOME]"))

    def test_importar_goemotions_raiva_sem_disapproval(self):
        import json
        import tempfile
        from pathlib import Path

        from django.core.management import call_command

        from .models import RotuloEmocao

        linhas = [{"id": "e1", "ekman": ["anger"], "original": ["disapproval"]},
                  {"id": "e2", "ekman": ["anger", "joy"], "original": ["annoyance", "joy"]}]
        with tempfile.TemporaryDirectory() as d:
            arq = Path(d) / "t.jsonl"
            arq.write_text("".join(json.dumps({**l, "split": "dev", "texto": "x", "texto_pt": "y"}) + "\n"
                                   for l in linhas))
            call_command("importar_goemotions", arquivo=arq, stdout=open("/dev/null", "w"))
        rotulos = {r.mensagem.conversa.origem_id: r.emocoes for r in RotuloEmocao.objects.all()}
        self.assertEqual(rotulos, {"dev_e1": [], "dev_e2": ["alegria", "raiva"]})


class EmocoesTest(TestCase):
    def test_limiar_maximiza_f1_por_emocao(self):
        from .modelos.emocoes import ajustar_limiares

        # emoção 0 separa em 0.3; emoção 1 nunca aparece -> 0.5
        probs = [[0.9, 0.1], [0.35, 0.2], [0.2, 0.1], [0.1, 0.3]]
        y = [[1, 0], [1, 0], [0, 0], [0, 0]]
        self.assertEqual(ajustar_limiares(probs, y), [0.25, 0.5])

    def test_metricas_por_emocao_e_ic(self):
        from .avaliacao_emocoes import metricas

        y = [[1, 0, 0, 0, 0, 0], [0, 1, 0, 0, 0, 0], [0] * 6, [1, 1, 0, 0, 0, 0]]
        m = metricas(y, y, n_boot=50)
        self.assertEqual(m["por_emocao"]["alegria"]["f1"], 1.0)
        self.assertEqual(m["por_emocao"]["alegria"]["suporte"], 2)
        self.assertEqual(m["neutro_suporte"], 1)
        lo, hi = m["por_emocao"]["raiva"]["ic95"]
        self.assertLessEqual(lo, 1.0)
        self.assertEqual(hi, 1.0)

    def test_split_usa_original_e_recusa_fonte_sem_split(self):
        from .avaliacao_emocoes import split_emocoes

        dados = [{"fonte": "brighter_ptbr", "origem_id": "ptbr_dev_track_b_00001"},
                 {"fonte": "goemotions_pt", "origem_id": "test_abc"},
                 {"fonte": "goemotions_pt", "origem_id": "train_x_y"}]
        partes = split_emocoes(dados)
        self.assertEqual({k: len(v) for k, v in partes.items()},
                         {"validacao": 1, "teste_goemotions_pt": 1, "treino": 1})
        with self.assertRaises(ValueError):
            split_emocoes([{"fonte": "chat", "origem_id": "c1", "origem": "llm"}])
        # rótulo humano de chat real vira teste, nunca treino
        self.assertEqual(list(split_emocoes([{"fonte": "chat", "origem_id": "c1", "origem": "humano"}])),
                         ["teste_chat"])
