from django import forms
from .models import Devolucao


class PorUsuarioMixin:
    """Formulários que recebem user=... e limitam as listas à visão de loja."""

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)

        from .acesso import devolucoes_visiveis, lojas_visiveis

        if "loja" in self.fields:
            self.fields["loja"].queryset = lojas_visiveis(user)
            # portal.js põe uma caixa de busca (número ou parte do nome).
            self.fields["loja"].widget.attrs["data-busca"] = "Buscar loja pelo número ou nome"

        if "devolucao" in self.fields:
            self.fields["devolucao"].queryset = (
                devolucoes_visiveis(user).order_by("-id")
            )


class DevolucaoForm(PorUsuarioMixin, forms.ModelForm):

    data_solicitacao = forms.DateField(
        widget=forms.DateInput(
            attrs={"type": "date"}
        )
    )

    class Meta:

        model = Devolucao

        fields = [
            "tipo",
            "loja",
            "data_solicitacao",
            "motivo",
        ]


class ImportarDevolucaoForm(forms.Form):

    arquivo = forms.FileField(
        label="Planilha de Devolução"
    )


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):

    widget = MultipleFileInput

    def clean(self, data, initial=None):

        if isinstance(data, (list, tuple)):
            return data

        return [data]


class NovaCargaXMLMixin:
    """Quando a devolução já tem nota: complementar ou substituir, com
    justificativa. Obrigatórios só nesse caso (o serviço confere)."""

    def _campos_de_nova_carga(self):
        from .models import ImportacaoXML

        self.fields["modo"] = forms.ChoiceField(
            label="Esta devolução já tem nota. O novo XML é:",
            choices=[
                (ImportacaoXML.COMPLEMENTAR, "Nota complementar (soma ao fiscal que já existe)"),
                (ImportacaoXML.SUBSTITUICAO, "Substituir nota (troca as notas atuais; as antigas ficam guardadas no histórico)"),
            ],
            widget=forms.RadioSelect,
            required=False,
        )
        self.fields["justificativa"] = forms.CharField(
            label="Justificativa",
            widget=forms.Textarea(attrs={"rows": 3, "maxlength": 2000}),
            required=False,
        )


class ImportarXMLForm(NovaCargaXMLMixin, PorUsuarioMixin, forms.Form):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._campos_de_nova_carga()
        self.fields["modo"].label = "Se a devolução já tiver nota, o novo XML é:"
        # Enviada ao financeiro ou concluída: o XML não muda mais.
        self.fields["devolucao"].queryset = self.fields["devolucao"].queryset.exclude(
            status__in=Devolucao.STATUS_ENCERRADOS
        )

    devolucao = forms.ModelChoiceField(
        queryset=Devolucao.objects.none(),
        label="Devolução"
    )

    arquivos_xml = MultipleFileField(
        label="XMLs de Origem"
    )

class ImportarXMLDevolucaoForm(NovaCargaXMLMixin, forms.Form):

    arquivos_xml = MultipleFileField(
        label="XMLs de Origem"
    )

    def __init__(self, *args, tem_xml=False, **kwargs):
        super().__init__(*args, **kwargs)
        if tem_xml:
            self._campos_de_nova_carga()

class AnaliseDivergenciaForm(PorUsuarioMixin, forms.Form):

    devolucao = forms.ModelChoiceField(
        queryset=Devolucao.objects.none(),
        label="Devolução"
    )

class ImportarProdutosForm(forms.Form):

    arquivo = forms.FileField(
        label="Base de Produtos"
    )

from .models import SolicitacaoDevolucao


class SolicitacaoDevolucaoForm(PorUsuarioMixin, forms.ModelForm):

    class Meta:

        model = SolicitacaoDevolucao

        fields = [

            "loja",

            "motivo",

            "observacao"
        ]

class ItemSolicitacaoForm(forms.Form):

    ean = forms.CharField(
        label="EAN",
        max_length=20
    )


# Fotos dos itens: o navegador já reduz antes de enviar; aqui vale o
# mesmo limite para quem envia sem essa redução (e a Vercel recusa
# acima de cerca de 4,5 MB). Toda foto é guardada em JPEG de até
# 1600 px no lado maior, o que mantém cada uma em poucas centenas de KB.
FOTO_LIMITE_BYTES = 4 * 1024 * 1024
FOTO_LADO_MAXIMO = 1600
FOTO_PIXELS_MAXIMO = 40_000_000  # ~ 7700 x 5200: acima disso, recusa
FOTO_QUALIDADE = 80


def reduzir_foto(arquivo):
    """A foto em JPEG, girada pela orientação da câmera e com no máximo
    FOTO_LADO_MAXIMO px no lado maior."""

    import io
    import os

    from django.core.files.base import ContentFile
    from PIL import Image, ImageOps

    arquivo.seek(0)

    try:
        # Só estes leitores: os demais formatos do Pillow nem são abertos.
        imagem = Image.open(arquivo, formats=("JPEG", "PNG", "WEBP"))
        largura, altura = imagem.size
        if largura * altura > FOTO_PIXELS_MAXIMO:
            raise forms.ValidationError(
                "Foto com resolução grande demais. Tire a foto de novo ou envie uma imagem menor."
            )
        imagem = ImageOps.exif_transpose(imagem)
        imagem.thumbnail((FOTO_LADO_MAXIMO, FOTO_LADO_MAXIMO))
        if imagem.mode != "RGB":
            fundo = Image.new("RGB", imagem.size, "white")
            convertida = imagem.convert("RGBA")
            fundo.paste(convertida, mask=convertida.getchannel("A"))
            imagem = fundo
        saida = io.BytesIO()
        imagem.save(saida, "JPEG", quality=FOTO_QUALIDADE, optimize=True)
    except forms.ValidationError:
        raise
    except Exception:
        raise forms.ValidationError("O arquivo enviado não é uma imagem válida.")

    nome = os.path.splitext(os.path.basename(arquivo.name or "foto"))[0][:80] or "foto"
    return ContentFile(saida.getvalue(), name=f"{nome}.jpg")


class FotoItemForm(forms.Form):

    # FileField, e não ImageField: o ImageField abre o arquivo com todos os
    # leitores do Pillow antes de qualquer conferência nossa.
    foto = forms.FileField(
        error_messages={"required": "Selecione uma foto."}
    )

    def clean_foto(self):
        foto = self.cleaned_data["foto"]

        if foto.size > FOTO_LIMITE_BYTES:
            raise forms.ValidationError(
                "Foto grande demais (máximo de 4 MB). Envie uma imagem menor."
            )

        return reduzir_foto(foto)


class VersaoRegraForm(forms.Form):

    titulo = forms.CharField(
        label="Resumo da alteração",
        max_length=200
    )

    arquivo = forms.FileField(
        label="Word atualizado (opcional, substitui o texto abaixo)",
        required=False,
        widget=forms.FileInput(attrs={"accept": ".docx"})
    )

    texto = forms.CharField(
        label="Texto das regras",
        required=False,
        widget=forms.Textarea(attrs={"rows": 24})
    )

    base = forms.IntegerField(
        widget=forms.HiddenInput
    )


class ConvidarUsuarioForm(forms.Form):

    nome = forms.CharField(
        label="Nome completo",
        max_length=300
    )

    email = forms.EmailField(
        label="E-mail",
        help_text="O link para criar a senha vai para este e-mail."
    )

    usuario = forms.RegexField(
        label="Usuário (para entrar no portal)",
        max_length=150,
        regex=r"^[\w.@+-]+$",
        error_messages={
            "invalid": "Use só letras, números e os sinais . @ + - _ (sem espaço)."
        },
        help_text="Ex.: luisa.souza"
    )

    papel = forms.ChoiceField(
        label="Perfil",
        choices=[]
    )

    loja = forms.ModelChoiceField(
        label="Loja",
        queryset=None,
        required=False,
        help_text="Obrigatória para o perfil Loja."
    )

    def __init__(self, *args, **kwargs):

        from .models import Loja, PerfilUsuario

        super().__init__(*args, **kwargs)
        self.fields["papel"].choices = PerfilUsuario.PAPEIS
        self.fields["loja"].queryset = Loja.objects.all()

    def clean_email(self):

        from django.contrib.auth.models import User

        email = self.cleaned_data["email"].strip().lower()

        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Já existe um usuário com este e-mail.")

        return email

    def clean_usuario(self):

        from django.contrib.auth.models import User

        usuario = self.cleaned_data["usuario"].strip()

        if User.objects.filter(username__iexact=usuario).exists():
            raise forms.ValidationError("Este usuário já existe. Escolha outro.")

        return usuario

    def clean(self):

        from .models import PerfilUsuario

        dados = super().clean()

        if dados.get("papel") == PerfilUsuario.LOJA and not dados.get("loja"):
            self.add_error("loja", "Escolha a loja da pessoa.")

        return dados


class EnviarXMLLojaForm(forms.Form):
    """A loja envia o XML da nota da devolução (antes ia por e-mail)."""

    arquivos_xml = MultipleFileField(
        label="XML da nota fiscal",
        help_text="O arquivo .xml da nota. Pode escolher mais de um."
    )

    observacao = forms.CharField(
        label="Observação (opcional)",
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 2})
    )
