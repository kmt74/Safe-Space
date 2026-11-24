"""Durable social actions; saved lists are private and reposts stay moderated."""

import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from .auth import current_user
from .db import get_db
from .models import Comment, CommentLike, CommentRepost, CommentSave, ReviewCase, uid
from .responses import (
    CommentResponse,
    ConversationResponse,
    DeletedCommentResponse,
    FeedItem,
    ReactionResponse,
)
from .services import audit, comment_view, comments_view, public_comment, public_comments

router = APIRouter(prefix="/api/comments", tags=["social"])


@router.delete("/{comment_id}", response_model=DeletedCommentResponse)
def delete_own_content(comment_id: str, u=Depends(current_user), db=Depends(get_db)):
    comment = db.get(Comment, comment_id)
    if not comment or comment.author_id != u.id:
        raise HTTPException(404, "Không tìm thấy nội dung của bạn.")
    # Serialize against moderator decisions before marking the content as deleted.
    case = db.scalar(
        select(ReviewCase).where(ReviewCase.comment_id == comment_id).with_for_update()
    )
    changed = db.execute(
        update(Comment)
        .where(Comment.id == comment_id, Comment.author_id == u.id, Comment.status != "DELETED")
        .values(status="DELETED", deleted_at=time.time())
    ).rowcount
    if changed:
        # Analysis may have created a case while this request waited for the comment row.
        case = case or db.scalar(
            select(ReviewCase).where(ReviewCase.comment_id == comment_id).with_for_update()
        )
        if case:
            case.status = "CLOSED"
            case.version += 1
            case.context_version = uid()
        audit(db, u.id, "COMMENT_DELETED", comment_id, parent_id=comment.parent_id)
    db.commit()
    return {"ok": True, "id": comment_id, "parent_id": comment.parent_id}


@router.get("/public/{comment_id}", response_model=CommentResponse)
def public_post(comment_id: str, u=Depends(current_user), db=Depends(get_db)):
    comment = public_comment(db, comment_id)
    return comment_view(db, comment, user_id=u.id)


@router.get("/conversation/{comment_id}", response_model=ConversationResponse)
def conversation(
    comment_id: str,
    offset: int = Query(0, ge=0),
    u=Depends(current_user),
    db=Depends(get_db),
):
    comment = public_comment(db, comment_id)
    ancestors = []
    parent_id = comment.parent_id
    while parent_id:
        parent = db.get(Comment, parent_id)
        ancestors.append(parent)
        parent_id = parent.parent_id
    replies = list(
        db.scalars(
            select(Comment)
            .where(Comment.parent_id == comment.id, public_comments())
            .order_by(Comment.created, Comment.id)
            .offset(offset)
            .limit(50)
        )
    )
    return {
        "post": comment_view(db, comment, user_id=u.id),
        "ancestors": comments_view(db, list(reversed(ancestors)), user_id=u.id),
        "replies": comments_view(db, replies, user_id=u.id),
    }


@router.get("/saved", response_model=list[CommentResponse])
def saved(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    u=Depends(current_user),
    db=Depends(get_db),
):
    rows = list(
        db.scalars(
            select(Comment)
            .join(CommentSave, CommentSave.comment_id == Comment.id)
            .where(CommentSave.user_id == u.id, public_comments())
            .order_by(CommentSave.created.desc(), CommentSave.id)
            .offset(offset)
            .limit(limit)
        )
    )
    return comments_view(db, rows, user_id=u.id)


@router.get("/reposts", response_model=list[FeedItem])
def reposts(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    u=Depends(current_user),
    db=Depends(get_db),
):
    rows = db.execute(
        select(Comment, CommentRepost)
        .join(CommentRepost, CommentRepost.comment_id == Comment.id)
        .where(CommentRepost.user_id == u.id, public_comments())
        .order_by(CommentRepost.created.desc(), CommentRepost.id)
        .offset(offset)
        .limit(limit)
    ).all()
    views = comments_view(db, [comment for comment, repost in rows], user_id=u.id)
    return [
        {
            **view,
            "reposted_by": u.name,
            "reposted_at": repost.created,
            "feed_key": "repost-" + repost.id,
        }
        for view, (comment, repost) in zip(views, rows)
    ]


@router.put(
    "/{comment_id}/{reaction}", operation_id="add_comment_reaction", response_model=ReactionResponse
)
@router.delete(
    "/{comment_id}/{reaction}",
    operation_id="remove_comment_reaction",
    response_model=ReactionResponse,
)
def set_reaction(
    comment_id: str,
    reaction: Literal["like", "save", "repost"],
    request: Request,
    u=Depends(current_user),
    db=Depends(get_db),
):
    comment = public_comment(db, comment_id)
    model = {"like": CommentLike, "save": CommentSave, "repost": CommentRepost}[reaction]
    condition = (model.comment_id == comment_id, model.user_id == u.id)
    if request.method == "DELETE":
        db.execute(delete(model).where(*condition))
    elif not db.scalar(select(model.id).where(*condition)):
        db.add(model(comment_id=comment_id, user_id=u.id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        # Concurrent identical PUT requests have the same successful final state.
        if request.method != "PUT" or not db.scalar(select(model.id).where(*condition)):
            raise
    return {"ok": True, **comment_view(db, comment, user_id=u.id)}
