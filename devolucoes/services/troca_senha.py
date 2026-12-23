"""Troca obrigatória da senha provisória.

Quem recebe uma senha de outra pessoa (cadastro ou troca de senha feitos
pela Administração) ou entra pela primeira vez fica no grupo
"Trocar a senha no próximo login". Enquanto estiver nele, o portal só
abre a tela de troca de senha. Ao trocar, sai do grupo.

Quem cria a própria senha pelo link do convite não precisa trocar.
"""

from django.contrib.auth.models import Group


GRUPO = "Trocar a senha no próximo login"
CHAVE_SESSAO = "trocar_senha"


def exigir_troca(usuario):
    grupo, _ = Group.objects.get_or_create(name=GRUPO)
    usuario.groups.add(grupo)


def precisa_trocar(usuario):
    return usuario.groups.filter(name=GRUPO).exists()


def liberar(usuario):
    usuario.groups.remove(*Group.objects.filter(name=GRUPO))
